package com.sidx1.wifirssi

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.view.View
import android.widget.*
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import org.json.JSONObject
import java.util.Locale

/**
 * One screen with one instruction on it at a time.
 *
 * The coach card (title + detail + optional button) is the single source of truth
 * for "what do I do now": allow the camera, wait for the position lock, connect
 * to the computer, walk to the waypoint, mark it. Everything technical is hidden
 * behind "Show technical details".
 */
class MainActivity : AppCompatActivity() {
    private lateinit var tracker: ArCoreTracker
    private val streamer = UdpStreamer()
    private val handler = Handler(Looper.getMainLooper())
    private var connected = false
    private var linked = false
    private var paused = false
    private var addressShown = true
    private var cameraDenials = 0
    private var permissionRequestInFlight = false
    private var startResult: StartResult? = null
    private var started = false
    private var trackingState = "IDLE"
    private var failureReason = "NONE"
    private var lockedMs = 0L
    private var lastSendMs = 0L
    private var lastUiMs = 0L
    private var lastWaypointId = ""
    private var progressText = ""
    private var guidanceLine = ""
    private var targetLine = "Target: —"
    private var surveyStatus = ""
    private var linkAddress = ""
    private var linkHint: String? = null
    private var xyz = doubleArrayOf(0.0, 0.0, 0.0)
    private var coachAction: (() -> Unit)? = null

    private lateinit var host: EditText; private lateinit var port: EditText; private lateinit var waypoint: EditText
    private lateinit var coordinates: TextView; private lateinit var tracking: TextView; private lateinit var stats: TextView
    private lateinit var waypointChip: TextView; private lateinit var waypointCard: TextView; private lateinit var waypointProgress: TextView
    private lateinit var link: TextView; private lateinit var linkAction: TextView; private lateinit var linkDot: View
    private lateinit var guidance: TextView; private lateinit var markHint: TextView; private lateinit var targetChip: View
    private lateinit var coachTitle: TextView; private lateinit var coachDetail: TextView; private lateinit var coachButton: Button
    private lateinit var markButton: Button; private lateinit var connectButton: Button; private lateinit var addressFields: View
    private lateinit var advanced: View; private lateinit var advancedToggle: TextView; private lateinit var trackingRaw: TextView
    private lateinit var targetRaw: TextView; private lateinit var trackingDot: View; private lateinit var reticle: ReticleView

    override fun onCreate(state: Bundle?) {
        super.onCreate(state); setContentView(R.layout.activity_main)
        host = findViewById(R.id.host); port = findViewById(R.id.port); waypoint = findViewById(R.id.waypoint)
        coordinates = findViewById(R.id.coordinates); tracking = findViewById(R.id.tracking); stats = findViewById(R.id.stats)
        waypointChip = findViewById(R.id.waypoint_id); waypointCard = findViewById(R.id.waypoint_id_card); waypointProgress = findViewById(R.id.waypoint_progress)
        link = findViewById(R.id.link); linkAction = findViewById(R.id.link_action); linkDot = findViewById(R.id.link_dot)
        guidance = findViewById(R.id.guidance); markHint = findViewById(R.id.mark_hint); targetChip = findViewById(R.id.target_chip)
        coachTitle = findViewById(R.id.coach_title); coachDetail = findViewById(R.id.coach_detail); coachButton = findViewById(R.id.coach_action)
        markButton = findViewById(R.id.mark); connectButton = findViewById(R.id.connect); addressFields = findViewById(R.id.address_fields)
        advanced = findViewById(R.id.advanced); advancedToggle = findViewById(R.id.advanced_toggle)
        trackingRaw = findViewById(R.id.tracking_raw); targetRaw = findViewById(R.id.target_raw)
        trackingDot = findViewById(R.id.tracking_dot); reticle = findViewById(R.id.reticle)

        val prefs = getSharedPreferences(CONNECTION, MODE_PRIVATE)
        host.setText(prefs.getString("host", host.text.toString()))
        port.setText(prefs.getString("port", port.text.toString()))

        tracker = ArCoreTracker(this, findViewById(R.id.ar_surface)) { info -> runOnUiThread { onTracking(info) } }

        coachButton.setOnClickListener { coachAction?.invoke() }
        connectButton.setOnClickListener { if (connected) disconnect() else doConnect() }
        markButton.setOnClickListener { markPosition() }
        findViewById<Button>(R.id.reset).setOnClickListener { resetOrigin() }
        findViewById<Button>(R.id.pause).setOnClickListener { togglePause() }
        findViewById<View>(R.id.link_row).setOnClickListener { if (connected) { addressShown = !addressShown; render() } }
        advancedToggle.setOnClickListener {
            advanced.visibility = if (advanced.visibility == View.VISIBLE) View.GONE else View.VISIBLE
            render()
        }

        if (!hasCameraPermission()) askCameraPermission()
        render()
    }

    override fun onResume() {
        super.onResume()
        // The ARCore install prompt fires from here so a missing runtime is
        // fetched on every launch, not just the first. A camera permission
        // dialog that is still up would stack its window on top of it, so wait
        // for that answer first; the callback starts the tracker itself.
        if (!permissionRequestInFlight) startTracker()
    }

    override fun onPause() { tracker.pause(); super.onPause() }
    override fun onDestroy() { handler.removeCallbacksAndMessages(null); streamer.close(); tracker.close(); super.onDestroy() }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode != CAMERA_REQUEST) return
        permissionRequestInFlight = false
        if (hasCameraPermission()) { cameraDenials = 0; startTracker() } else { cameraDenials++; render() }
    }

    // --- ARCore ---------------------------------------------------------------

    private fun hasCameraPermission() = checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED

    private fun askCameraPermission() {
        permissionRequestInFlight = true
        requestPermissions(arrayOf(Manifest.permission.CAMERA), CAMERA_REQUEST)
    }

    private fun openAppSettings() {
        startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", packageName, null)))
    }

    /** Starts ARCore and reports the result to the coach card instead of failing silently. */
    private fun startTracker() {
        startResult = tracker.resume()
        render()
    }

    /** A camera update from ARCore: keep the position, then refresh the screen when the story changes. */
    private fun onTracking(info: TrackingInfo) {
        val wasWarm = lockedMs >= LOCK_MS
        val changed = info.state != trackingState || info.failure != failureReason
        trackingState = info.state; failureReason = info.failure; lockedMs = info.lockedMs
        started = true
        if (trackingState == "TRACKING") {
            // ARCore: +X right, +Y up, -Z forward. Mapper: X width, Y depth/forward, Z height.
            xyz = doubleArrayOf(info.xyz[0].toDouble(), -info.xyz[2].toDouble(), info.xyz[1].toDouble())
        }
        coordinates.text = String.format(Locale.US, "X %.2f  Y %.2f  Z %.2f m", xyz[0], xyz[1], xyz[2])
        val now = System.currentTimeMillis()
        if (connected && trackingState == "TRACKING" && !paused && now - lastSendMs >= SEND_MS) {
            lastSendMs = now
            streamer.sendPosition(xyz[0], xyz[1], xyz[2], "TRACKING")
            stats.text = "Packets sent: ${streamer.sent}"
        }
        if (changed || wasWarm != lockedMs >= LOCK_MS || now - lastUiMs >= UI_MS) { lastUiMs = now; render() }
    }

    // --- Connection ------------------------------------------------------------

    private fun doConnect() {
        val address = host.text.toString().trim()
        val portNumber = port.text.toString().toIntOrNull() ?: DEFAULT_PORT
        if (address.isEmpty()) {
            linkHint = "Type the address shown on the computer first"
            render(); return
        }
        connectButton.isEnabled = false
        Thread {
            val failure = try { streamer.connect(address, portNumber); null } catch (e: Exception) { e.javaClass.simpleName }
            runOnUiThread {
                connectButton.isEnabled = true
                if (failure != null) {
                    linkHint = "Could not use $address — check the address printed on the computer"
                    render(); return@runOnUiThread
                }
                getSharedPreferences(CONNECTION, MODE_PRIVATE).edit().putString("host", address).putString("port", portNumber.toString()).apply()
                linkAddress = "$address:$portNumber"
                streamer.startGuidance { message -> runOnUiThread { applyGuidance(message) } }
                connected = true; linked = false; paused = false; addressShown = false; lastWaypointId = ""
                linkHint = null
                handler.removeCallbacks(noAnswer)
                handler.postDelayed(noAnswer, ANSWER_TIMEOUT_MS)
                streamer.sendHello()
                handler.removeCallbacks(hello)
                handler.postDelayed(hello, HELLO_INTERVAL_MS)
                render()
            }
        }.start()
    }

    private fun disconnect() {
        handler.removeCallbacks(noAnswer)
        handler.removeCallbacks(hello)
        streamer.close()
        connected = false; linked = false; paused = false; linkHint = null; lastWaypointId = ""
        findViewById<Button>(R.id.pause).text = "Pause updates"
        render()
    }

    /** Nothing has answered yet: say what to check rather than leaving a silent screen. */
    private val noAnswer = Runnable {
        if (connected && !linked) {
            linkHint = "No answer yet — open the Android survey tab on the computer and check you are on the same Wi-Fi"
            render()
        }
    }

    /**
     * Keeps knocking until the computer answers. Tracking may not have started yet,
     * so the phone cannot rely on position packets alone to prove the link works.
     */
    private val hello = object : Runnable {
        override fun run() {
            if (!connected || linked) return
            streamer.sendHello()
            handler.postDelayed(this, HELLO_INTERVAL_MS)
        }
    }

    // --- Waypoints -------------------------------------------------------------

    /** Reads a NEXT_WAYPOINT packet: shows the waypoint id large and fills the mark field. */
    private fun applyGuidance(raw: String) {
        if (!linked) { linked = true; linkHint = null; handler.removeCallbacks(noAnswer) }
        val json = try { JSONObject(raw) } catch (_: Exception) { render(); return }
        if (json.optString("type") != "NEXT_WAYPOINT") { render(); return }
        val id = json.optString("waypoint_id", "")
        val progress = json.optInt("progress", -1)
        val remaining = json.optInt("remaining", -1)
        progressText = if (progress >= 0 && remaining >= 0) "$progress of ${progress + remaining} done" else ""
        surveyStatus = json.optString("status")
        if (id.isNotEmpty() && id != lastWaypointId) { lastWaypointId = id; waypoint.setText(id) }
        guidanceLine = describeGuidance(json)
        targetLine = describeTarget(json)
        render()
    }

    private fun describeGuidance(json: JSONObject): String {
        val parts = mutableListOf<String>()
        val info = json.optJSONObject("guidance")
        if (info != null) {
            val step = info.optDouble("suggested_distance_m", Double.NaN)
            val direction = info.optString("direction")
            val distance = info.optDouble("distance_m", Double.NaN)
            if (!step.isNaN() && direction.isNotEmpty()) parts += String.format(Locale.US, "%.1f m %s", step, direction)
            if (!distance.isNaN()) parts += String.format(Locale.US, "%.1f m in total", distance)
            if (parts.isEmpty() && direction.isNotEmpty()) parts += direction
        }
        val status = plainStatus(json.optString("status"))
        if (status.isNotEmpty()) parts += status
        return if (parts.isEmpty()) "Guidance received" else parts.joinToString("  ·  ")
    }

    private fun describeTarget(json: JSONObject): String {
        val target = json.optJSONArray("target_xyz") ?: return targetLine
        if (target.length() != 3) return targetLine
        return try { String.format(Locale.US, "Target (%.1f, %.1f, %.1f) m", target.getDouble(0), target.getDouble(1), target.getDouble(2)) }
        catch (_: Exception) { targetLine }
    }

    private fun plainStatus(status: String) = when (status) {
        "Running" -> "Survey running"
        "Paused" -> "Survey paused"
        "Complete" -> "Survey complete"
        "Idle" -> "Survey idle"
        else -> status
    }

    private fun markPosition() {
        val id = waypoint.text.toString().trim()
        if (id.isEmpty()) { toast("No waypoint yet — start the survey on the computer"); return }
        if (lastWaypointId.isNotEmpty() && id != lastWaypointId) {
            toast("The computer is asking for $lastWaypointId, sending $id anyway")
        }
        streamer.sendMark(xyz[0], xyz[1], xyz[2], id)
        toast(String.format(Locale.US, "Marked %s at (%.1f, %.1f, %.1f)", id, xyz[0], xyz[1], xyz[2]))
    }

    private fun resetOrigin() {
        if (trackingState != "TRACKING") { toast("Point at the room first and wait for the position to lock"); return }
        tracker.resetOrigin()
        xyz = doubleArrayOf(0.0, 0.0, 0.0)
        coordinates.text = "X 0.00  Y 0.00  Z 0.00 m"
        toast("This spot is now (0, 0, 0)")
        render()
    }

    private fun togglePause() {
        paused = !paused
        findViewById<Button>(R.id.pause).text = if (paused) "Resume updates" else "Pause updates"
        render()
    }

    // --- Screen ----------------------------------------------------------------

    /** Refreshes every text, colour and enable state from the current facts. */
    private fun render() {
        renderTrackingChip()
        renderWaypointCard()
        renderConnection()
        renderMarkState()
        renderCoach()
        trackingRaw.text = if (failureReason == "NONE") "ARCore: $trackingState" else "ARCore: $trackingState · $failureReason"
        targetRaw.text = targetLine
        stats.text = "Packets sent: ${streamer.sent}"
        // Raw numbers only appear once the technical details are open, so the
        // camera view keeps just the plain-language chips.
        val technical = advanced.visibility == View.VISIBLE
        advancedToggle.text = if (technical) "Hide technical details" else "Show technical details"
        coordinates.visibility = if (technical) View.VISIBLE else View.GONE
    }

    private fun renderTrackingChip() {
        val text: String
        val color: Int
        when {
            !hasCameraPermission() -> { text = "Camera permission needed"; color = R.color.state_bad }
            startResult is StartResult.NeedsInstall -> { text = "Installing ARCore…"; color = R.color.state_wait }
            startResult is StartResult.Unavailable -> { text = "AR unavailable"; color = R.color.state_bad }
            !started -> { text = "Starting the camera…"; color = R.color.state_idle }
            trackingState == "TRACKING" && paused -> { text = "Updates paused"; color = R.color.state_wait }
            trackingState == "TRACKING" && lockedMs < LOCK_MS -> { text = "Finding your position…"; color = R.color.state_wait }
            trackingState == "TRACKING" -> { text = "Position locked"; color = R.color.state_ready }
            trackingState == "PAUSED" || trackingState == "STOPPED" -> { text = "Camera paused"; color = R.color.state_idle }
            failureReason == "EXCESSIVE_MOTION" -> { text = "Move more slowly"; color = R.color.state_wait }
            failureReason == "INSUFFICIENT_FEATURES" -> { text = "Point at textured surfaces"; color = R.color.state_wait }
            failureReason == "INSUFFICIENT_LIGHT" -> { text = "Too dark"; color = R.color.state_wait }
            failureReason == "BAD_STATE" || failureReason == "CAMERA_UNAVAILABLE" -> { text = "Camera unavailable"; color = R.color.state_bad }
            else -> { text = "Looking for your position…"; color = R.color.state_wait }
        }
        tracking.text = text
        tintDot(trackingDot, color)
        reticle.setLocked(isSettled() && !paused)
    }

    /** Tracking long enough to trust: the lock chip, the reticle and the coach all agree. */
    private fun isSettled() = trackingState == "TRACKING" && lockedMs >= LOCK_MS

    private fun renderWaypointCard() {
        if (lastWaypointId.isEmpty()) {
            targetChip.visibility = View.GONE
            waypointChip.text = "—"; waypointCard.text = "—"; waypointProgress.text = ""
            guidance.text = if (connected) "Waiting for the computer…" else "Connect to see the next waypoint"
        } else {
            targetChip.visibility = View.VISIBLE
            waypointChip.text = lastWaypointId; waypointCard.text = lastWaypointId; waypointProgress.text = progressText
            guidance.text = guidanceLine
        }
    }

    private fun renderConnection() {
        tintDot(linkDot, when { connected && linked -> R.color.state_ready; connected -> R.color.state_wait; else -> R.color.state_idle })
        link.text = linkHint ?: when {
            connected && linked -> "Connected to $linkAddress — tap to change"
            connected -> "Sending to $linkAddress — waiting for the computer"
            else -> "Not connected to the computer"
        }
        linkAction.visibility = if (connected) View.VISIBLE else View.GONE
        linkAction.text = if (addressShown) "Hide" else "Change"
        addressFields.visibility = if (!connected || addressShown) View.VISIBLE else View.GONE
        connectButton.text = if (connected) "Disconnect" else "Connect"
    }

    private fun renderMarkState() {
        val locked = trackingState == "TRACKING"
        markButton.isEnabled = connected && locked && !paused
        markHint.text = when {
            !connected -> "Connect to the computer first"
            !locked -> "Wait until the position locks"
            paused -> "Resume updates first"
            else -> "Records exactly where you are standing"
        }
    }

    /** The one instruction on the screen: what to do right now. */
    private fun renderCoach() {
        var title = ""
        var detail = ""
        var label: String? = null
        var action: (() -> Unit)? = null
        val locked = trackingState == "TRACKING"
        when {
            !hasCameraPermission() -> {
                title = "Camera access needed"
                detail = "ARCore works out where you are by looking at the room through the camera."
                if (cameraDenials >= 2) { label = "Open settings"; action = { openAppSettings() } }
                else { label = "Allow camera"; action = { askCameraPermission() } }
            }
            startResult is StartResult.NeedsInstall -> {
                title = "Installing ARCore…"
                detail = "ARCore is a separate free app that does the tracking, and this phone has not got it. Confirm the Google Play window, then come back here."
                label = "Try again"; action = { startTracker() }
            }
            startResult is StartResult.Unavailable -> {
                title = "AR cannot start"
                detail = (startResult as StartResult.Unavailable).reason
                label = "Try again"; action = { startTracker() }
            }
            !started -> { title = "Starting the camera…"; detail = "One moment while AR wakes up." }
            locked && lockedMs < LOCK_MS -> { title = "Finding your position…"; detail = "Move the phone slowly in a circle around the room until it locks on." }
            locked && !connected -> { title = "Ready to survey"; detail = "Now type the address shown on the computer and tap Connect." }
            locked && paused -> { title = "Position updates paused"; detail = "The computer cannot see where you are. Tap Resume updates when you want to carry on." }
            locked && surveyStatus == "Complete" -> { title = "Survey complete"; detail = "Nothing left to mark — export the results on the computer." }
            locked && lastWaypointId.isEmpty() -> { title = "Connected to the computer"; detail = "Start the survey on the computer and the next waypoint will appear here." }
            locked -> {
                title = "Walk to waypoint $lastWaypointId"
                detail = "$guidanceLine — tap Mark position when you are standing on it."
            }
            trackingState == "PAUSED" || trackingState == "STOPPED" -> {
                title = "Camera paused"
                detail = "Bring the app back to the front to keep tracking."
                label = "Restart camera"; action = { startTracker() }
            }
            failureReason == "EXCESSIVE_MOTION" -> { title = "Slow down"; detail = "Move the phone more gently so ARCore can keep up." }
            failureReason == "INSUFFICIENT_FEATURES" -> { title = "Point at the room"; detail = "Aim at textured surfaces such as walls, furniture or posters." }
            failureReason == "INSUFFICIENT_LIGHT" -> { title = "Too dark"; detail = "Turn on a light so the camera can see the room." }
            failureReason == "BAD_STATE" || failureReason == "CAMERA_UNAVAILABLE" -> {
                title = "Camera unavailable"; detail = "Close other camera apps, then tap Try again."
                label = "Try again"; action = { startTracker() }
            }
            else -> { title = "Looking for your position"; detail = "Move the phone slowly in a circle until the position locks." }
        }
        if (coachTitle.text != title) coachTitle.text = title
        if (coachDetail.text != detail) coachDetail.text = detail
        coachAction = action
        if (label == null) { coachButton.visibility = View.GONE } else {
            coachButton.visibility = View.VISIBLE
            if (coachButton.text != label) coachButton.text = label
        }
    }

    private fun tintDot(view: View, colorRes: Int) {
        val color = ContextCompat.getColor(this, colorRes)
        (view.background as? GradientDrawable)?.setColor(color) ?: view.setBackgroundColor(color)
    }

    private fun toast(message: String) = Toast.makeText(this, message, Toast.LENGTH_SHORT).show()

    companion object {
        private const val CAMERA_REQUEST = 10
        private const val CONNECTION = "connection"
        private const val DEFAULT_PORT = 5005
        private const val SEND_MS = 100L
        private const val UI_MS = 100L
        private const val LOCK_MS = 1200L
        private const val ANSWER_TIMEOUT_MS = 4000L
        private const val HELLO_INTERVAL_MS = 2000L
    }
}
