package com.sidx1.wifirssi

import android.Manifest
import android.os.Bundle
import android.widget.*
import androidx.appcompat.app.AppCompatActivity

class MainActivity : AppCompatActivity() {
    private lateinit var tracker: ArCoreTracker; private val streamer = UdpStreamer(); private var connected = false
    private var xyz = doubleArrayOf(0.0, 0.0, 0.0)
    private lateinit var host: EditText; private lateinit var port: EditText; private lateinit var waypoint: EditText; private lateinit var coordinates: TextView; private lateinit var tracking: TextView; private lateinit var stats: TextView
    override fun onCreate(state: Bundle?) { super.onCreate(state); setContentView(R.layout.activity_main); requestPermissions(arrayOf(Manifest.permission.CAMERA), 10); tracker = ArCoreTracker(this); tracker.start()
        host=findViewById(R.id.host); port=findViewById(R.id.port); waypoint=findViewById(R.id.waypoint); coordinates=findViewById(R.id.coordinates); tracking=findViewById(R.id.tracking); stats=findViewById(R.id.stats)
        val guidance = findViewById<TextView>(R.id.guidance)
        findViewById<Button>(R.id.connect).setOnClickListener { if (!connected) { streamer.connect(host.text.toString(), port.text.toString().toIntOrNull() ?: 5005); streamer.startGuidance { message -> runOnUiThread { guidance.text = "Computer guidance: $message" } }; connected=true; (it as Button).text="Disconnect" } else { streamer.close(); connected=false; (it as Button).text="Connect" } }
        findViewById<Button>(R.id.reset).setOnClickListener { xyz=doubleArrayOf(0.0,0.0,0.0); updateUi("TRACKING") }
        findViewById<Button>(R.id.mark).setOnClickListener { if (connected) streamer.sendMark(xyz[0],xyz[1],xyz[2],waypoint.text.toString()) }
        findViewById<Button>(R.id.pause).setOnClickListener { tracking.text="Survey paused (position stream remains available)" }
    }
    private fun updateUi(state: String) { coordinates.text="X %.3f  Y %.3f  Z %.3f m".format(xyz[0],xyz[1],xyz[2]); tracking.text="ARCore: $state"; if (connected) { streamer.sendPosition(xyz[0],xyz[1],xyz[2],state); stats.text="Packets sent: ${streamer.sent}" } }
    override fun onDestroy() { streamer.close(); tracker.close(); super.onDestroy() }
}
