# Android ARCore companion

This is a native Kotlin Android Studio project. It sends two distinct UDP
message types to the desktop mapper: continuous `POSITION_UPDATE` packets and
explicit `WAYPOINT_MARK` packets. The desktop remains authoritative for the
waypoint sequence. ARCore uses +X right, +Y up, -Z forward; the mapper stores
the transformed room coordinates in metres. Resetting the origin is supported.

Build with Android Studio or the command-line Gradle build (SDK 35), install on
an ARCore-capable device, enter the computer's LAN IP and UDP port 5005, then
connect. The address and port are stored after a successful Connect, so the next
session only needs the Connect button. The computer's Android survey tab prints
both values to copy over.

Incoming `NEXT_WAYPOINT` packets are parsed instead of dumped as JSON: the
waypoint id appears in large text, the progress count follows it, the target
coordinate and distance are spelled out, and the id is copied into the waypoint
field whenever it changes, so **Mark / Confirm Position** needs no typing. The
link line shows `Connected to <ip>:<port>` once the computer answers.

Camera permission and ARCore support are required; internet permission is used
for UDP communication with the desktop. The app now uses a
real ARCore session and camera preview, streams tracking poses at about 10 Hz,
and converts ARCore (+X right, +Y up, -Z forward) to mapper (X width, Y depth,
Z height) coordinates. The debug APK is still under testing and has not been
validated on a physical ARCore phone in this repository environment.
