# Masterbuilt for Home Assistant (unofficial)

A Home Assistant custom integration for Masterbuilt WiFi grills and smokers that use the **Masterbuilt app** (developed and tested on the **710 WiFi Digital Electric Smoker**).

> **Not affiliated with, endorsed by, or supported by Masterbuilt or Middleby Outdoor.** This integration talks to the same cloud service the Masterbuilt app uses, based on observing that app's network traffic. Masterbuilt can change or block it at any time. Use at your own risk, and check Masterbuilt's terms of service for yourself.

**Status: v0.1, early.** Reading state and changing the set temperature have been tested by hand against a 710. The integration as a whole is new, so expect rough edges and please open issues.

## What you get

For each grill or smoker on your Masterbuilt account:

| Entity | Type | Notes |
|---|---|---|
| Cabinet temperature | sensor | `mainTemp` |
| Probe 1–4 | sensor | unknown when a probe isn't plugged in |
| Set temperature | number | **changes the smoker's set temp** |
| Probe N alarm | number | *experimental, disabled by default* |
| Door | binary sensor | |
| Heating | binary sensor | element currently on |
| Power | binary sensor | |
| Cook running | binary sensor | |
| WiFi signal, Error codes | diagnostic | WiFi signal disabled by default |

Temperatures follow the unit set on the device (°F or °C).

Updates are pushed live over MQTT (AWS IoT), with REST polling every 5 minutes as a fallback.

## How it works

- **Login:** `POST https://cas.masterbuilt.com/api/v1/auth/login` with your app email and password (and the app's `client-id` header) returns a bearer token.
- **Devices:** `GET /api/v1/paired-device` lists your paired devices with their device id and AWS IoT thing name.
- **State:** `GET /api/v1/paired-device/<id>/shadows/current?thing_name=<thing>` returns the AWS IoT device shadow.
- **Live updates and control:** MQTT over `wss://<iot-endpoint>/mqtt`. The MQTT username is the bearer token plus `?x-amz-customauthorizer-name=<authorizer>`. The integration subscribes to `$aws/things/<thing>/shadow/update/documents` and sets temperature by publishing `{"state":{"desired":{"heat":{"t2":{"trgt":225}}}}}` to `$aws/things/<thing>/shadow/update`.

More detail is in [docs/API.md](docs/API.md).

## Installation

### HACS (custom repository)

1. HACS → ⋮ → **Custom repositories** → add `https://github.com/jasonlshelton/ha-masterbuilt` as type **Integration**.
2. Install **Masterbuilt (unofficial)** and restart Home Assistant.

### Manual

Copy `custom_components/masterbuilt` into your HA `config/custom_components/` folder and restart.

## Setup

**Settings → Devices & services → Add integration → Masterbuilt (unofficial)**. You'll need:

- Your Masterbuilt app **email and password**
- Three values from the Masterbuilt app itself: the **app client ID**, the **AWS IoT authorizer name**, and the **AWS IoT endpoint**

This repo deliberately doesn't ship those app values. You can find them by watching the app's traffic once:

1. Install [mitmproxy](https://mitmproxy.org/) on a computer and run `mitmweb --mode wireguard`.
2. On an **iPhone or iPad**, install the WireGuard app, scan the QR code mitmweb shows, and turn the tunnel on. Visit `http://mitm.it`, install the iOS profile, then enable it under **Settings → General → About → Certificate Trust Settings**. (Only have Android? See [Using Android](#using-android) below. Borrowing any iPhone or iPad for 10 minutes is still the easiest route.)
3. Open the Masterbuilt app, log out, and log back in.
4. In mitmweb:
   - **App client ID:** open the `POST cas.masterbuilt.com/api/v1/auth/login` request and copy the value of the `client-id` header.
   - **IoT endpoint:** find the `wss://...amazonaws.com/mqtt` flow and copy the host (`xxxxxxxx-ats.iot.<region>.amazonaws.com`).
   - **Authorizer name:** in that flow's **WebSocket** tab, open the first outgoing message (the MQTT CONNECT) and scroll right. After the token there's `?x-amz-customauthorizer-name=<name>&...`. Copy just the name.
5. Turn off the tunnel and remove the mitmproxy profile from the device when you're done.

If Masterbuilt changes these values in a future app release, update them under the integration's **Configure** button. You don't need to remove and re-add it.

### Using Android

Routing the traffic works the same as on iOS: install the WireGuard app and scan mitmweb's QR code. The catch is the certificate. Since Android 7, apps ignore certificates you install yourself unless the app opts in, so the Masterbuilt app will refuse mitmproxy's certificate and you'll see failed connections and no data. Pick one way around it:

**Option 1: patch the app with apk-mitm (no root needed)**

1. Get the Masterbuilt APK, either from your phone (`adb shell pm path <package>`, then `adb pull` each file it lists) or from a mirror such as APKMirror. If the app ships as split APKs (`.apks`/`.xapk`), apk-mitm handles those too.
2. On a computer with Node.js, run `npx apk-mitm <file>`. It rewrites the app's network security config to trust user certificates and re-signs it.
3. Uninstall the Play Store version, then install the patched one (`adb install` the output, or `adb install-multiple` for split APKs).
4. With the WireGuard tunnel on, visit `http://mitm.it`, download the Android certificate, and install it under **Settings → Security → Encryption & credentials → Install a certificate → CA certificate**. The exact path varies by phone.
5. Follow step 3 onward in the main instructions.

Notes: the patched app can't update from the Play Store, so uninstall it and reinstall from the Play Store when you're done. If the app ever adds certificate pinning or checks its own signature, the patched copy may refuse to connect; the iOS app showed no pinning as of v1.1.44.

**Option 2: a rooted phone**

Install mitmproxy's certificate into the *system* certificate store with a Magisk module. On Android 14 and later, system certificates live in a different place, so use a module that supports that. The unmodified Play Store app will then trust mitmproxy.

**Option 3: an Android emulator**

In Android Studio, create a virtual device with a **Google APIs** image (not a Google Play image, which can't be rooted). Run `adb root`, push mitmproxy's certificate into the system store, then sideload the Masterbuilt APK. It's the most setup, but it doesn't touch your real phone.

When you're done with any option, remove mitmproxy's certificate and turn off the tunnel.

## Known limitations

- **Cloud only.** The 710 has no local API (all ports closed); everything goes through Masterbuilt's cloud.
- **App session conflicts are untested.** It's not yet known whether logging in from Home Assistant signs the phone app out, or the other way around. Please report what you see.
- **Probe alarms are experimental.** The command format is inferred, not captured from the app.
- **Only the 710 has been seen so far.** Gravity Series and other app-connected models will probably need tweaks (different heat zones or fields). Diagnostics output from other models is very welcome; download it from the device page, which redacts credentials.

## Contributing

Issues and PRs welcome, especially diagnostics from other Masterbuilt models.

## License

MIT
