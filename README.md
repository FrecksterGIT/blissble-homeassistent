# Bliss Smart Blinds (BLE) for Home Assistant

Native Home Assistant integration for Hunter Douglas **Bliss Smart Blinds**
motors over Bluetooth Low Energy. No MQTT broker or extra container needed: it
uses Home Assistant's own Bluetooth stack, so it works with a local Bluetooth
adapter and with ESPHome Bluetooth proxies.

The protocol is ported from [viggfred/blissble](https://github.com/viggfred/blissble)
(Go, MIT). This is an unofficial project, not endorsed by Hunter Douglas.

## Features

- Automatic discovery of blinds over Bluetooth
- Cover entity: open, close, stop, set position (0 = closed, 100 = open)
- Opening/closing state while the blind moves (position is followed until it stops)
- Battery state sensor (normal / low / no battery)
- Options for direction, motor range, refresh interval and idle disconnect

## Supported motors

Motors advertising a BLE name like `HD1000`, `HD1001`, `HD1200`, `HD1300`,
`HD3600`–`HD3900`, or the Bliss GATT service
`00010203-0405-0607-0809-0a0b0c0d1910`. Developed against the HD1300 protocol
description; other models probably work, reports welcome.

## Requirements

- Home Assistant 2025.2 or newer
- The **Bluetooth** integration set up with an adapter in range of the blinds,
  or an ESPHome Bluetooth proxy near them

## Installation

### HACS (recommended)

1. In HACS, open the ⋮ menu (top right) > **Custom repositories**.
2. Add `https://github.com/FrecksterGIT/blissble-homeassistent` with type
   **Integration**.
3. Search for **Bliss Smart Blinds (BLE)**, download it, and restart Home Assistant.

### Manual

Copy `custom_components/bliss_ble` into your Home Assistant
`/config/custom_components/` folder and restart Home Assistant.

## Setup

1. Close the Bliss app on your phone; the motor may accept only one connection.
2. The blind should show up as **Discovered** under Settings > Devices & Services.
   Otherwise use **Add Integration** > *Bliss Smart Blinds (BLE)*.
3. Home Assistant connects once and logs in to check that the blind answers.

## Options

| Option | Default | Meaning |
|---|---|---|
| Invert direction | off | Turn on if open and closed are swapped. Swaps positions and the open/close commands. |
| Motor position range | 1000 | 1000 for HD1300-class motors (16-bit positions), 100 for motors that take a one-byte position. |
| Status refresh interval | 30 min | How often to connect and read position and battery. 0 disables periodic refresh. |
| Disconnect after idle | 30 s | Drop the Bluetooth link this long after the last command. 0 keeps it open (highest battery use). |

## Limitations

- Position and battery can only be read over a connection, not from
  advertisements. Moves made with the remote or the app show up at the next
  refresh or command.
- The protocol has no real authentication or encryption: anyone in Bluetooth
  range can control the blind.

## Troubleshooting

Enable debug logging; every frame sent and received is logged as hex:

```yaml
logger:
  logs:
    custom_components.bliss_ble: debug
```

## Development

Tests run inside the Home Assistant container image, which already ships
`bleak` and `bleak-retry-connector`:

```sh
./scripts/test.sh
```

## License

MIT, see [LICENSE](LICENSE). The ported protocol code keeps the original
blissble notice in `custom_components/bliss_ble/LICENSE.blissble`.
