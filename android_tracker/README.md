# Android ARCore companion

This is a native Kotlin Android Studio project. It sends two distinct UDP
message types to the desktop mapper: continuous `POSITION_UPDATE` packets and
explicit `WAYPOINT_MARK` packets. The desktop remains authoritative for the
waypoint sequence. ARCore uses +X right, +Y up, -Z forward; the mapper stores
the transformed room coordinates in metres. Resetting the origin is supported.

Build with Android Studio (SDK 35), install on an ARCore-capable device, enter
the computer's LAN IP and UDP port 5005, then connect. Camera permission and
ARCore support are required. This starter companion exposes the complete
network/protocol boundary; camera-session rendering and computer-to-phone
guidance UI should be expanded before production field use.
