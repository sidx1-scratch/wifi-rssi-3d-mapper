package com.sidx1.wifirssi

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import android.widget.*
import androidx.appcompat.app.AppCompatActivity
import org.json.JSONObject
import java.util.Locale

class MainActivity : AppCompatActivity() {
    private lateinit var tracker: ArCoreTracker
    private val streamer = UdpStreamer()
    private var connected = false
    private var linked = false
    private var lastSendMs = 0L
    private var lastWaypointId = ""
    private var xyz = doubleArrayOf(0.0, 0.0, 0.0)
    private lateinit var host: EditText; private lateinit var port: EditText; private lateinit var waypoint: EditText
    private lateinit var coordinates: TextView; private lateinit var tracking: TextView; private lateinit var stats: TextView
    private lateinit var waypointId: TextView; private lateinit var link: TextView; private lateinit var guidance: TextView

    override fun onCreate(state: Bundle?) {
        super.onCreate(state); setContentView(R.layout.activity_main)
        host = findViewById(R.id.host); port = findViewById(R.id.port); waypoint = findViewById(R.id.waypoint); coordinates = findViewById(R.id.coordinates); tracking = findViewById(R.id.tracking); stats = findViewById(R.id.stats)
        waypointId = findViewById(R.id.waypoint_id); link = findViewById(R.id.link); guidance = findViewById(R.id.guidance)
        val prefs = getSharedPreferences(CONNECTION, MODE_PRIVATE)
        host.setText(prefs.getString("host", host.text.toString()))
        port.setText(prefs.getString("port", port.text.toString()))
        tracker = ArCoreTracker(this, findViewById(R.id.ar_surface)) { position, stateName -> runOnUiThread {
            if (stateName == "TRACKING") {
                // ARCore: +X right, +Y up, -Z forward.
                // Mapper: X width, Y depth/forward, Z height.
                xyz = doubleArrayOf(position[0].toDouble(), -position[2].toDouble(), position[1].toDouble())
            }
            coordinates.text = "X %.3f  Y %.3f  Z %.3f m".format(xyz[0], xyz[1], xyz[2]); tracking.text = "ARCore: $stateName"
            val now = System.currentTimeMillis()
            if (connected && stateName == "TRACKING" && now - lastSendMs >= 100L) { lastSendMs = now; streamer.sendPosition(xyz[0], xyz[1], xyz[2], stateName); stats.text = "Packets sent: ${streamer.sent}" }
        } }
        findViewById<Button>(R.id.connect).setOnClickListener { button ->
            if (!connected) {
                val address = host.text.toString().trim()
                val portNumber = port.text.toString().toIntOrNull() ?: 5005
                prefs.edit().putString("host", address).putString("port", portNumber.toString()).apply()
                streamer.connect(address, portNumber)
                streamer.startGuidance { message -> runOnUiThread { applyGuidance(message, address, portNumber) } }
                connected = true; linked = false; lastWaypointId = ""
                link.text = "Sending to $address:$portNumber — waiting for the computer"
                (button as Button).text = "Disconnect"
            }
            else { streamer.close(); connected = false; linked = false; (button as Button).text = "Connect"; link.text = "Not connected" }
        }
        findViewById<Button>(R.id.reset).setOnClickListener { tracker.resetOrigin(); xyz = doubleArrayOf(0.0, 0.0, 0.0) }
        findViewById<Button>(R.id.mark).setOnClickListener { if (connected) streamer.sendMark(xyz[0], xyz[1], xyz[2], waypoint.text.toString()) }
        findViewById<Button>(R.id.pause).setOnClickListener { tracking.text = "Survey paused (tracking remains available)" }
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            tracking.text = "Camera permission is required for ARCore tracking"
            requestPermissions(arrayOf(Manifest.permission.CAMERA), CAMERA_REQUEST)
        }
    }
    override fun onResume() {
        super.onResume()
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            if (!tracker.resume()) tracking.text = "ARCore could not start. Check device support."
        }
    }
    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == CAMERA_REQUEST && grantResults.firstOrNull() != PackageManager.PERMISSION_GRANTED) {
            tracking.text = "Camera permission denied. Grant it in app settings to use ARCore tracking."
        }
    }

    /** Reads a NEXT_WAYPOINT packet: shows the waypoint id large and fills the mark field. */
    private fun applyGuidance(raw: String, address: String, portNumber: Int) {
        if (!linked) { linked = true; link.text = "Connected to $address:$portNumber" }
        val json = try { JSONObject(raw) } catch (_: Exception) { guidance.text = raw; return }
        if (json.optString("type") != "NEXT_WAYPOINT") { guidance.text = raw; return }
        val id = json.optString("waypoint_id", "")
        val progress = json.optInt("progress", -1)
        val remaining = json.optInt("remaining", -1)
        val total = progress + remaining
        waypointId.text = if (id.isEmpty()) "Waypoint: —"
        else if (total > 0) "Waypoint $id   ·   $progress/$total done"
        else "Waypoint $id"
        if (id.isNotEmpty() && id != lastWaypointId) { lastWaypointId = id; waypoint.setText(id) }
        guidance.text = describeGuidance(json)
    }

    private fun describeGuidance(json: JSONObject): String {
        val parts = mutableListOf<String>()
        val target = json.optJSONArray("target_xyz")
        if (target != null && target.length() == 3) {
            parts += String.format(Locale.US, "Target (%.1f, %.1f, %.1f) m",
                target.getDouble(0), target.getDouble(1), target.getDouble(2))
        }
        val info = json.optJSONObject("guidance")
        if (info != null) {
            val distance = info.optDouble("distance_m", Double.NaN)
            if (!distance.isNaN()) {
                parts += String.format(Locale.US, "%.1f m %s", distance, info.optString("direction"))
            }
        }
        val status = json.optString("status")
        if (status.isNotEmpty()) parts += status
        return if (parts.isEmpty()) "Guidance received" else parts.joinToString("  ·  ")
    }

    override fun onPause() { tracker.pause(); super.onPause() }
    override fun onDestroy() { streamer.close(); tracker.close(); super.onDestroy() }
    companion object { private const val CAMERA_REQUEST = 10; private const val CONNECTION = "connection" }
}
