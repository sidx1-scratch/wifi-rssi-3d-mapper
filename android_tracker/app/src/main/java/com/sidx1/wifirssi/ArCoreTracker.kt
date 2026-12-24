package com.sidx1.wifirssi

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.SurfaceTexture
import android.net.Uri
import android.opengl.GLES11Ext
import android.opengl.GLES20
import android.opengl.GLSurfaceView
import android.os.SystemClock
import android.view.Surface
import com.google.ar.core.ArCoreApk
import com.google.ar.core.Config
import com.google.ar.core.Session
import com.google.ar.core.TrackingState
import com.google.ar.core.exceptions.CameraNotAvailableException
import com.google.ar.core.exceptions.UnavailableApkTooOldException
import com.google.ar.core.exceptions.UnavailableArcoreNotInstalledException
import com.google.ar.core.exceptions.UnavailableDeviceNotCompatibleException
import com.google.ar.core.exceptions.UnavailableException
import com.google.ar.core.exceptions.UnavailableSdkTooOldException
import com.google.ar.core.exceptions.UnavailableUserDeclinedInstallationException
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import javax.microedition.khronos.egl.EGLConfig
import javax.microedition.khronos.opengles.GL10

/** One camera update: the phone position plus the state the UI should explain. */
data class TrackingInfo(
    val xyz: FloatArray,
    val state: String,
    val failure: String,
    val lockedMs: Long
)

/** Why ARCore did or did not start, in a form the coach card can act on. */
sealed class StartResult {
    object Ready : StartResult()
    object NeedsInstall : StartResult()
    object NeedsCamera : StartResult()
    data class Unavailable(val reason: String) : StartResult()
}

/** ARCore session plus a minimal camera-background renderer. */
class ArCoreTracker(private val activity: Activity, renderView: GLSurfaceView, private val onPose: (TrackingInfo) -> Unit) : GLSurfaceView.Renderer {
    val view = renderView
    private var session: Session? = null
    private var resumed = false
    private var textureId = 0
    private var surfaceTexture: SurfaceTexture? = null
    private var program = 0
    private var latestPose: FloatArray? = null
    private var origin = floatArrayOf(0f, 0f, 0f)
    private var lockStartMs = 0L
    private var installResult: StartResult? = null
    private var installResultAt = 0L
    private val quad = buffer(floatArrayOf(-1f, -1f, 1f, -1f, -1f, 1f, 1f, 1f))

    init { view.setEGLContextClientVersion(2); view.setRenderer(this); view.renderMode = GLSurfaceView.RENDERMODE_CONTINUOUSLY }

    /** Starts (or restarts) tracking and says what happened, so the UI never has to guess. */
    fun resume(): StartResult {
        // The ARCore runtime is a separate Play Store app, not part of this APK.
        // Ask for it on every launch — even before the camera permission is
        // granted — so a first run installs it without anyone hunting for it.
        val install = installArCore()
        if (install != null) return install
        if (resumed) { view.onResume(); return StartResult.Ready }
        if (activity.checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            return StartResult.NeedsCamera
        }
        return try {
            if (session == null) session = Session(activity)
            val config = session!!.config
            config.updateMode = Config.UpdateMode.LATEST_CAMERA_IMAGE
            session!!.configure(config)
            session!!.resume()
            if (textureId != 0) view.queueEvent { session?.setCameraTextureName(textureId) }
            view.onResume()
            resumed = true
            StartResult.Ready
        } catch (_: CameraNotAvailableException) {
            StartResult.Unavailable("The camera is busy — close other camera apps and try again.")
        } catch (e: Exception) {
            StartResult.Unavailable("ARCore could not start (${e.javaClass.simpleName}). Tap Try again.")
        }
    }

    /** null means the ARCore runtime is installed and ready to use. */
    private fun installArCore(): StartResult? {
        // The permission callback and onResume can restart the tracker within the
        // same instant; one install prompt is enough.
        val cached = installResult
        if (cached != null && SystemClock.uptimeMillis() - installResultAt < INSTALL_RETRY_MS) return cached
        val now = SystemClock.uptimeMillis()
        // Nothing can be installed without a store to install from: say that
        // instead of waiting on a Google Play window that never opens.
        val market = Intent(Intent.ACTION_VIEW, Uri.parse("market://details?id=com.google.ar.core"))
        val result = if (market.resolveActivity(activity.packageManager) == null) {
            StartResult.Unavailable("ARCore cannot be installed here: this phone has no app store that offers it.")
        } else try {
            when (ArCoreApk.getInstance().requestInstall(activity, true)) {
                ArCoreApk.InstallStatus.INSTALLED -> null
                ArCoreApk.InstallStatus.INSTALL_REQUESTED -> StartResult.NeedsInstall
                else -> StartResult.Unavailable("ARCore cannot be installed here — Google Play does not offer it on this phone.")
            }
        } catch (_: UnavailableDeviceNotCompatibleException) {
            StartResult.Unavailable("This phone does not support ARCore, so it cannot be used for the survey.")
        } catch (_: UnavailableArcoreNotInstalledException) {
            StartResult.NeedsInstall
        } catch (_: UnavailableUserDeclinedInstallationException) {
            StartResult.NeedsInstall
        } catch (_: UnavailableSdkTooOldException) {
            StartResult.Unavailable("ARCore here is out of date. Update Google Play Services for AR.")
        } catch (_: UnavailableApkTooOldException) {
            StartResult.Unavailable("Google Play Services for AR is out of date. Update it and try again.")
        } catch (e: UnavailableException) {
            StartResult.Unavailable("ARCore could not start (${e.javaClass.simpleName}). Tap Try again.")
        } catch (e: Exception) {
            StartResult.Unavailable("ARCore could not start (${e.javaClass.simpleName}). Tap Try again.")
        }
        installResult = result
        installResultAt = now
        return result
    }

    fun pause() { resumed = false; lockStartMs = 0L; view.onPause(); try { session?.pause() } catch (_: Exception) {} }
    fun resetOrigin() { latestPose?.let { origin = it.copyOf() } }
    fun close() { resumed = false; try { session?.close() } catch (_: Exception) {}; session = null; surfaceTexture?.release() }

    override fun onSurfaceCreated(gl: GL10?, config: EGLConfig?) {
        textureId = createExternalTexture(); surfaceTexture = SurfaceTexture(textureId); program = createProgram(VERTEX, FRAGMENT); session?.setCameraTextureName(textureId)
    }
    override fun onSurfaceChanged(gl: GL10?, width: Int, height: Int) { GLES20.glViewport(0, 0, width, height); session?.setDisplayGeometry(Surface.ROTATION_0, width, height) }
    override fun onDrawFrame(gl: GL10?) {
        val current = session ?: return
        try {
            val frame = current.update(); surfaceTexture?.updateTexImage(); val camera = frame.camera
            val state = camera.trackingState.name
            val failure = camera.trackingFailureReason.name
            val now = SystemClock.uptimeMillis()
            if (camera.trackingState == TrackingState.TRACKING) {
                if (lockStartMs == 0L) lockStartMs = now
                val pose = camera.pose; val raw = floatArrayOf(pose.tx(), pose.ty(), pose.tz()); latestPose = raw
                onPose(TrackingInfo(floatArrayOf(raw[0] - origin[0], raw[1] - origin[1], raw[2] - origin[2]), state, failure, now - lockStartMs))
            } else {
                lockStartMs = 0L
                onPose(TrackingInfo(floatArrayOf(0f, 0f, 0f), state, failure, 0L))
            }
            drawCamera()
        } catch (_: Exception) { lockStartMs = 0L; onPose(TrackingInfo(floatArrayOf(0f, 0f, 0f), "PAUSED", "NONE", 0L)) }
    }
    private fun drawCamera() {
        GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT); GLES20.glUseProgram(program)
        val position = GLES20.glGetAttribLocation(program, "aPosition"); val sampler = GLES20.glGetUniformLocation(program, "uTexture")
        GLES20.glEnableVertexAttribArray(position); GLES20.glVertexAttribPointer(position, 2, GLES20.GL_FLOAT, false, 0, quad)
        GLES20.glActiveTexture(GLES20.GL_TEXTURE0); GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, textureId); GLES20.glUniform1i(sampler, 0)
        GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4); GLES20.glDisableVertexAttribArray(position)
    }
    private fun buffer(values: FloatArray): FloatBuffer = ByteBuffer.allocateDirect(values.size * 4).order(ByteOrder.nativeOrder()).asFloatBuffer().apply { put(values); position(0) }
    private fun createExternalTexture(): Int { val ids = IntArray(1); GLES20.glGenTextures(1, ids, 0); GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, ids[0]); GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR); GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR); GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE); GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE); return ids[0] }
    private fun createProgram(vertex: String, fragment: String): Int { fun shader(type: Int, source: String): Int { val id = GLES20.glCreateShader(type); GLES20.glShaderSource(id, source); GLES20.glCompileShader(id); return id }; val id = GLES20.glCreateProgram(); GLES20.glAttachShader(id, shader(GLES20.GL_VERTEX_SHADER, vertex)); GLES20.glAttachShader(id, shader(GLES20.GL_FRAGMENT_SHADER, fragment)); GLES20.glLinkProgram(id); return id }
    companion object {
        private const val INSTALL_RETRY_MS = 1500L
        private const val VERTEX = "attribute vec2 aPosition; varying vec2 vUv; void main(){vUv=(aPosition+1.0)*0.5;gl_Position=vec4(aPosition,0.0,1.0);}"
        private const val FRAGMENT = "#extension GL_OES_EGL_image_external : require\nprecision mediump float;uniform samplerExternalOES uTexture;varying vec2 vUv;void main(){gl_FragColor=texture2D(uTexture,vUv);}"
    }
}
