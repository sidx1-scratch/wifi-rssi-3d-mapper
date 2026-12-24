package com.sidx1.wifirssi

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.util.AttributeSet
import android.view.View

/**
 * The mark point in the middle of the camera view. It stays dim while ARCore is
 * still working out where the phone is and lights up once the position locks, so
 * the surveyor can see where "Mark position" will record without reading any text.
 */
class ReticleView @JvmOverloads constructor(
    context: Context, attrs: AttributeSet? = null, defStyle: Int = 0
) : View(context, attrs, defStyle) {
    private val ring = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeWidth = 3f * density(context)
        color = Color.WHITE
    }
    private val dot = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE }
    private var locked = false

    /** Lit up (green centre) once the phone has a stable position. */
    fun setLocked(value: Boolean) {
        if (locked != value) { locked = value; invalidate() }
    }

    override fun onDraw(canvas: Canvas) {
        val cx = width / 2f
        val cy = height / 2f
        val radius = minOf(cx, cy) - ring.strokeWidth
        ring.alpha = if (locked) 210 else 80
        dot.alpha = if (locked) 230 else 90
        dot.color = if (locked) Color.rgb(46, 125, 50) else Color.WHITE
        canvas.drawCircle(cx, cy, radius, ring)
        canvas.drawCircle(cx, cy, 5f * density(context), dot)
    }

    private fun density(context: Context) = context.resources.displayMetrics.density
}
