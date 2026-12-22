package com.sidx1.wifirssi

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import android.widget.*
import androidx.appcompat.app.AppCompatActivity

class MainActivity : AppCompatActivity() {
    private lateinit var tracker: ArCoreTracker
    private val streamer = UdpStreamer()
    private var connected = false
    private var lastSendMs = 0L
    private var xyz = doubleArrayOf(0.0, 0.0, 0.0)
    private lateinit var host: EditText; private lateinit var port: EditText; private lateinit var waypoint: EditText
    private lateinit var coordinates: TextView; private lateinit var tracking: TextView; private lateinit var stats: TextView

    override fun onCreate(state: Bundle?) {
        super.onCreate(state); setContentView(R.layout.activity_main)
        host = findViewById(R.id.host); port = findViewById(R.id.port); waypoint = findViewById(R.id.waypoint); coordinates = findViewById(R.id.coordinates); tracking = findViewById(R.id.tracking); stats = findViewById(R.id.stats)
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
            if (!connected) { streamer.connect(host.text.toString(), port.text.toString().toIntOrNull() ?: 5005); streamer.startGuidance { message -> runOnUiThread { findViewById<TextView>(R.id.guidance).text = "Computer guidance: $message" } }; connected = true; (button as Button).text = "Disconnect" }
            else { streamer.close(); connected = false; (button as Button).text = "Connect" }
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
    override fun onPause() { tracker.pause(); super.onPause() }
    override fun onDestroy() { streamer.close(); tracker.close(); super.onDestroy() }
    companion object { private const val CAMERA_REQUEST = 10 }
}
