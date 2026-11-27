package com.sidx1.wifirssi

import android.app.Activity
import com.google.ar.core.Session
import com.google.ar.core.TrackingState

class ArCoreTracker(private val activity: Activity) {
    var session: Session? = null; private set
    var origin = floatArrayOf(0f, 0f, 0f)
    fun start(): Boolean = try { session = Session(activity); true } catch (_: Exception) { false }
    fun resetOrigin(pose: FloatArray) { origin = pose.copyOf() }
    fun relative(pose: FloatArray): FloatArray = floatArrayOf(pose[0]-origin[0], pose[1]-origin[1], pose[2]-origin[2])
    fun state(): String = if (session?.update()?.camera?.trackingState == TrackingState.TRACKING) "TRACKING" else "PAUSED"
    fun close() { session?.close(); session = null }
}
