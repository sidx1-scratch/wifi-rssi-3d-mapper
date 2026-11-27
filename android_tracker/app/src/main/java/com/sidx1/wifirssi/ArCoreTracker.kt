package com.sidx1.wifirssi

import android.app.Activity
import android.graphics.SurfaceTexture
import android.opengl.GLES11Ext
import android.opengl.GLES20
import android.opengl.GLSurfaceView
import android.view.Surface
import com.google.ar.core.ArCoreApk
import com.google.ar.core.Config
import com.google.ar.core.Session
import com.google.ar.core.TrackingState
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import javax.microedition.khronos.egl.EGLConfig
import javax.microedition.khronos.opengles.GL10

/** ARCore session plus a minimal camera-background renderer. */
class ArCoreTracker(private val activity: Activity, renderView: GLSurfaceView, private val onPose: (FloatArray, String) -> Unit) : GLSurfaceView.Renderer {
    val view = renderView
    private var session: Session? = null
    private var textureId = 0
    private var surfaceTexture: SurfaceTexture? = null
    private var program = 0
    private var latestPose: FloatArray? = null
    private var origin = floatArrayOf(0f, 0f, 0f)
    private val quad = buffer(floatArrayOf(-1f, -1f, 1f, -1f, -1f, 1f, 1f, 1f))

    init { view.setEGLContextClientVersion(2); view.setRenderer(this); view.renderMode = GLSurfaceView.RENDERMODE_CONTINUOUSLY }

    fun resume(): Boolean {
        return try {
            if (ArCoreApk.getInstance().requestInstall(activity, true) != ArCoreApk.InstallStatus.INSTALLED) return false
            if (session == null) session = Session(activity)
            val config = session!!.config
            config.updateMode = Config.UpdateMode.LATEST_CAMERA_IMAGE
            session!!.configure(config)
            session!!.resume()
            if (textureId != 0) view.queueEvent { session?.setCameraTextureName(textureId) }
            view.onResume(); true
        } catch (_: Exception) { false }
    }

    fun pause() { view.onPause(); try { session?.pause() } catch (_: Exception) {} }
    fun resetOrigin() { latestPose?.let { origin = it.copyOf() } }
    fun close() { try { session?.close() } catch (_: Exception) {}; session = null; surfaceTexture?.release() }

    override fun onSurfaceCreated(gl: GL10?, config: EGLConfig?) {
        textureId = createExternalTexture(); surfaceTexture = SurfaceTexture(textureId); program = createProgram(VERTEX, FRAGMENT); session?.setCameraTextureName(textureId)
    }
    override fun onSurfaceChanged(gl: GL10?, width: Int, height: Int) { GLES20.glViewport(0, 0, width, height); session?.setDisplayGeometry(Surface.ROTATION_0, width, height) }
    override fun onDrawFrame(gl: GL10?) {
        val current = session ?: return
        try {
            val frame = current.update(); surfaceTexture?.updateTexImage(); val camera = frame.camera; val state = camera.trackingState.name
            if (camera.trackingState == TrackingState.TRACKING) {
                val pose = camera.pose; val raw = floatArrayOf(pose.tx(), pose.ty(), pose.tz()); latestPose = raw
                onPose(floatArrayOf(raw[0] - origin[0], raw[1] - origin[1], raw[2] - origin[2]), state)
            } else onPose(floatArrayOf(0f, 0f, 0f), state)
            drawCamera()
        } catch (_: Exception) { onPose(floatArrayOf(0f, 0f, 0f), "PAUSED") }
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
    companion object { private const val VERTEX = "attribute vec2 aPosition; varying vec2 vUv; void main(){vUv=(aPosition+1.0)*0.5;gl_Position=vec4(aPosition,0.0,1.0);}"; private const val FRAGMENT = "#extension GL_OES_EGL_image_external : require\nprecision mediump float;uniform samplerExternalOES uTexture;varying vec2 vUv;void main(){gl_FragColor=texture2D(uTexture,vUv);}" }
}
