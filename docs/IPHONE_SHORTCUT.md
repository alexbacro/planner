# iPhone: one-tap "Sleep" widget

Goal: tap a widget, and your phone turns on Sleep Focus. The planner then works out the wake time: 8 hours, or earlier if a fixed event or hard alarm needs it. It sets the bedside clock and puts a backup alarm on the phone.

## Before you start
- The planner server must be running on your Mac (`./scripts/install.sh` keeps it running), and the Mac must be **awake and on the same Wi-Fi** when you tap the widget. After that the alarm lives on the clock and phone, so the Mac can sleep.
  - To keep the Mac reachable at bedtime: System Settings → Battery → Options → **"Prevent automatic sleeping on power adapter when the display is off"**, and leave it plugged in. Or just tap the widget before closing the lid.
  - Away from home Wi-Fi: install Tailscale on both devices and use the Mac's Tailscale name instead.
- Your **Mac address**: System Settings → General → Sharing → "Local hostname", e.g. `your-mac.local`.
- Your **token**: in the planner, open **Settings** (it's shown under "iPhone Shortcut").

## Build the shortcut (Shortcuts app → +)
1. **Set Focus**: *Sleep* → *Turn On* → *Until Turned Off*.
2. **Get Contents of URL**
   - URL: `http://your-mac.local:8765/api/sleep/start`
   - Method: **POST**
   - Headers: `X-Token` = *your token*
   - Request Body: JSON (leave empty)
3. **If** *Contents of URL* **has any value**
   1. **Get Dictionary Value** `wake` from *Contents of URL*
   2. **Get Dates from Input** (*Dictionary Value*)
   3. **Edit Sleep Alarm**: *Skip next* (optional, so the Health-schedule alarm doesn't also ring)
   4. **Add Alarm**: time = *Dates*, label `Planner`. This is your backup; switch this step off once the clock is reliable.
   5. **Get Dictionary Value** `reason` → **Show Notification** "Alarm *Dates* · *reason*"
4. **Otherwise** (Mac unreachable):
   1. **Adjust Date**: *Current Date* + 8 hours 15 minutes
   2. **Add Alarm**: *Adjusted Date*, label `Planner (offline)`
5. **End If**

Name it **Sleep**. Add it to the Home Screen as a Shortcuts widget, or put it on the Lock Screen or Action Button.

> On iOS 26 there may also be an automation trigger **"Sleep → Is Turned On"**. If you see it, you could run steps 2–5 from it instead, so that turning on Sleep any other way also sets the alarm. That trigger has been reported missing on some builds, so the widget is the reliable route.

## What the planner does
`POST /api/sleep/start` → `app/sleep.py`:
- wake = now + 15 min to fall asleep + 8 h
- If a **fixed** event comes earlier, wake = event − 60 min to get ready (−35 min more if it's downtown). Example: interview at 9 in the Loop → wake 7:25.
- A **hard alarm** ("wake me at 6:30 friday") wins if it's earlier.
- The response is `{"wake": "2026-12-15T07:25", "wake_label": "7:25am", "reason": "Job interview at 9am", "hours": 7.4, "device": {...}}`.
- If an alarm device is configured (Settings → `alarm_device` = `lametric`), it sets the clock's alarm too.

## LaMetric setup (once it arrives)
1. LaMetric app → device → Settings → **Device API key**. Note the device's IP address too; give it a fixed IP in your router if you can.
2. On the Mac: `curl -sk -u "dev:<API_KEY>" https://<IP>:4343/api/v2/device/apps/com.lametric.clock` → copy the widget id (the long key under `widgets`).
3. Planner → Settings: `alarm_device=lametric`, `lametric_ip`, `lametric_api_key`, `lametric_widget_id` → Save.
4. Birdsong: save a free recording (freesound.org #614924, CC0) as `app/static/birdsong.mp3`. Add `http://<mac>.local:8765/static/birdsong.mp3` as a custom radio station in the LaMetric app and select it. The planner sets alarms with "wake with radio" on.
5. Test: planner → Sleep tab → **Start now**. The clock should show the alarm.

## Phone calendar (optional)
Subscribe to `webcal://your-mac.local:8765/api/calendar.ics?token=<token>` (iPhone Settings → Calendar → Accounts → Add Subscribed Calendar). Your planner events then show up in Apple Calendar while you're on home Wi-Fi.
