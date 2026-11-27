# Masterbuilt cloud API notes

Observed from the Masterbuilt iOS app (v1.1.44) talking to a 710 WiFi Digital Electric Smoker (firmware 3.2.00). Values specific to the app (client ID, authorizer name, IoT endpoint) are intentionally left out.

## REST: `https://cas.masterbuilt.com/api/v1`

| Call | Notes |
|---|---|
| `POST /auth/login` | Body `{"username": "<email>", "password": "<password>"}`, header `client-id: <app client id>`. Returns `{"token": "<jwt>"}`. The JWT is HS256 and carries no `exp` claim. |
| `GET /user/me` | Account info |
| `GET /paired-device` | Paired devices |
| `GET /paired-device/<id>/shadows/current?thing_name=<thing>` | AWS IoT shadow document |
| `GET /paired-device/<ID>/sessions/last` | Last cook session / temperature history |
| `GET /paired-device/sessions` | Cook sessions |

Every call except login uses `Authorization: Bearer <token>`. `<id>` is the device's Bluetooth MAC in lowercase hex with no separators. (The ESP32's WiFi MAC is that value minus 2 in the last byte.)

## Shadow `state.reported` (710)

```json
{
  "model": "E:S:W710:1:D",
  "vers": "3.2.00",
  "mac": "<id>",
  "pwrOn": true,
  "fah": true,
  "engaged": true,
  "doorOpn": false,
  "mainTemp": 217,
  "heat": { "t2": { "heating": true, "trgt": 275, "intensity": 0, "max": 275, "min": 100 } },
  "errors": [0, 0, 0, 0, 0],
  "ssid": "<wifi>",
  "RSSI": -59,
  "probes": {
    "p1": { "temp": 152, "trgt": 165 },
    "p2": { "temp": 62, "trgt": 0 }
  }
}
```

Probes appear under `probes` only while they're plugged in.

## MQTT (AWS IoT)

- URL: `wss://<iot-endpoint>/mqtt`, WebSocket subprotocol `mqtt`, MQTT 3.1.1
- Client ID: any unique string (the app uses a random UUID)
- Username: `<token>?x-amz-customauthorizer-name=<authorizer>` (the app also appends SDK metadata parameters, which aren't needed)
- Password: none

Topics, where `<thing>` is the AWS IoT thing name from `/paired-device`:

| Topic | Direction | Use |
|---|---|---|
| `$aws/things/<thing>/shadow/update/documents` | subscribe | full previous/current document on every change |
| `$aws/things/<thing>/shadow/get` + `/get/accepted` | publish/subscribe | fetch the current document |
| `$aws/things/<thing>/shadow/update` | publish | commands, as `desired` state |

Set the temperature (captured from the app):

```json
{"state":{"desired":{"heat":{"t2":{"trgt":175}}}}}
```

The smoker itself also uses MQTT over TLS on port 8883 with a device certificate, publishing roughly every 5–7 seconds with a 10-second keepalive. Its traffic can't be intercepted; the app side is the useful one.
