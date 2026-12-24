package com.sidx1.wifirssi

import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.util.UUID
import java.util.concurrent.atomic.AtomicLong
import java.util.concurrent.Executors

class UdpStreamer {
    private var socket: DatagramSocket? = null
    private var host: InetAddress? = null
    private var port = 5005
    private val sequence = AtomicLong(0)
    @Volatile private var listening = false
    private var executor = Executors.newSingleThreadExecutor()
    var sent = 0L; private set
    fun connect(address: String, destinationPort: Int) { host = InetAddress.getByName(address); port = destinationPort; socket = DatagramSocket(); executor = Executors.newSingleThreadExecutor() }
    fun close() { listening = false; socket?.close(); socket = null; executor.shutdownNow() }
    fun startGuidance(onMessage: (String) -> Unit) {
        val source = socket ?: return
        listening = true
        // The loop owns this socket only: after a disconnect and reconnect the old
        // thread must exit instead of spinning on a socket that is already closed.
        Thread {
            val buffer = ByteArray(8192)
            while (listening && socket === source) try {
                val packet = DatagramPacket(buffer, buffer.size)
                source.receive(packet)
                onMessage(String(packet.data, 0, packet.length))
            } catch (_: Exception) { break }
        }.start()
    }
    fun sendPosition(x: Double, y: Double, z: Double, tracking: String) = send("""{"v":1,"type":"POSITION_UPDATE","device_id":"android-phone","seq":${sequence.incrementAndGet()},"ts_ms":${System.currentTimeMillis()},"xyz":[$x,$y,$z],"tracking":"$tracking"}""")
    fun sendHello() = send("""{"v":1,"type":"PHONE_HELLO","device_id":"android-phone","seq":${sequence.incrementAndGet()},"ts_ms":${System.currentTimeMillis()}}""")
    fun sendMark(x: Double, y: Double, z: Double, waypointId: String) = send("""{"v":1,"type":"WAYPOINT_MARK","device_id":"android-phone","seq":${sequence.incrementAndGet()},"ts_ms":${System.currentTimeMillis()},"xyz":[$x,$y,$z],"waypoint_id":"$waypointId","event_id":"${UUID.randomUUID()}","tracking":"TRACKING"}""")
    private fun send(text: String) { val target = host ?: return; val bytes = text.toByteArray(); try { executor.execute { try { socket?.send(DatagramPacket(bytes, bytes.size, target, port)); sent++ } catch (_: Exception) {} } } catch (_: Exception) {} }
}
