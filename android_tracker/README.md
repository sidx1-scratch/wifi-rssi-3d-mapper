# Android ARCore companion

This is a native Kotlin Android Studio project. It sends three UDP message
types to the desktop mapper: continuous `POSITION_UPDATE` packets, explicit
`WAYPOINT_MARK` packets, and a `PHONE_HELLO` that only exists so the phone can
tell a live link from a silent one. The desktop answers any of them with a
throttled `LINK_ACK`. The desktop remains authoritative for the waypoint
sequence. ARCore uses +X right, +Y up, -Z forward; the mapper stores the
transformed room coordinates in metres. Resetting the origin is supported.

## Using it

The screen shows one instruction at a time: the card under the camera view
always says what to do next, and the buttons that cannot do anything useful yet
are disabled with the reason printed underneath.

1. **Allow camera** the first time. If the permission has been refused twice,
   the button becomes **Open settings**, which jumps to the app's settings page.
2. **ARCore installs itself.** The APK does not carry the AR engine: on the
   first launch — and on any later launch where it is missing — the app asks
   Google Play to install *Google Play Services for AR* straight away. Confirm
   the window and come back; if it was dismissed, the card keeps **Try again**
   and the prompt repeats on the next launch. A phone that Google Play does not
   offer ARCore to is told so instead of showing a black screen, and a phone
   with no app store at all is told that too, rather than waiting for a window
   that will never open.
3. **Find your position.** Move the phone slowly in a circle around the room
   until the reticle in the middle of the camera view lights up and the chip in
   the corner reads `Position locked`. While ARCore is struggling, the chip and
   the card explain the actual reason in plain words — `Too dark`,
   `Move more slowly`, `Point at textured surfaces` — rather than an ARCore
   state name.
4. **Connect.** Type the address printed in the computer's **Android survey**
   tab and press **Connect**. The phone sends `PHONE_HELLO` immediately and
   every two seconds until the computer replies, so `Connected to <ip>:<port>`
   means the computer really hears you, not merely that a socket was opened.
   After four silent seconds the line says what to check instead. The address
   and port are stored after a successful Connect, and the fields hide
   themselves afterwards (the line offers **Change**), so the next session only
   needs the Connect button.
5. **Set (0,0,0) here** while standing at the origin of the room.
6. **Walk to the waypoint** shown as the large number in the waypoint card and
   in the chip on the camera view, then press **Mark position**. A toast
   confirms the id and the coordinate that was recorded. The id is copied in
   from the computer whenever it changes, so no typing is needed.

`Pause updates` really stops the position stream — the computer then treats the
phone position as stale — and `Resume updates` starts it again. The screen
stays on while the app is open, so walking between waypoints cannot time the
display out and pause tracking. Incoming `NEXT_WAYPOINT` packets show the id,
the progress count (`3 of 12 done`) and a plain guidance line such as
`2.4 m forward · 3.0 m in total · Survey running`.

Raw coordinates, the ARCore state name, the target coordinate, packet counts
and the waypoint id field all sit behind **Show technical details**, so the
camera view keeps only the plain-language chips.

### Running on an emulator

A standard emulator image has no app store, so ARCore cannot be installed
there and the card says exactly that — the app is meant for a real ARCore
phone. If the emulator itself dies with a segmentation fault during boot, relaunch
it with `-gpu host` instead of the default software renderer; SwiftShader
(`-gpu swiftshader_indirect`) crashes on some hosts, while `-no-window -gpu host`
boots headless in about 30 seconds on an Intel GPU.

## Building

Build with Android Studio or the command-line Gradle build (SDK 35) and install
on an ARCore-capable device. The computer's **Android survey** tab prints the
two values to copy over. Camera permission and ARCore support are required;
internet permission is used for UDP communication with the computer. The app
uses a real ARCore session and camera preview and streams tracking poses at
about 10 Hz. The debug APK is still under testing and has not been validated on
a physical ARCore phone in this repository environment.
