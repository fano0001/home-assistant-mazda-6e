# MQTT updates

Europe and Asia use a persistent MQTT connection for vehicle status reports.
Mapped reports update Home Assistant entities directly. A local MQTT broker is
not required.

## Connection and refresh

The integration loads a full snapshot before creating entities, then obtains
broker credentials and subscriptions from Mazda. EU uses the car's THU device
configuration through `ca-m.iov.changanauto.com.de`. Asia keeps its app-device
bootstrap through `cma-m.iov.changanauto.sg`.

The MQTT 5 connection uses validated TLS and subscribes to the configured
`properties/report`, `events/up`, login and status-response topics. It does not
send vehicle-control commands. Vehicles sharing a broker/login identity share
one session, with reports routed by their configured vehicle topics.

- Full reconciliation runs independently of push updates. **Configure** offers
  default, charging and parked intervals from 1 to 1,440 minutes. New entries
  default to 15 minutes for all three; existing entries use their previous
  interval until changed. Charging and paused charging use the charging
  interval. The parked interval applies after the configurable parked grace
  period (0–1,440 minutes, default 10) without charging; 0 applies it without
  delay. The grace period starts when parking is observed, resets when charging
  starts or the car is no longer parked, and restarts after integration reload.
  Other or unknown states use the default. For multiple vehicles the
  shortest applicable interval is used. Status changes can trigger an earlier
  refresh when the new interval has already elapsed.
- More frequent refreshes increase requests to Mazda and do not guarantee that
  the cloud has received a fresh reading from the car.
- EU full snapshots use HTTPS. Asia reads through the persistent MQTT session,
  avoiding a second connection with the same client ID.
- Reconnection requests a catch-up refresh. Failures retry from 5 seconds up to
  5 minutes, with fresh bootstrap credentials on each attempt.
- Disconnection or a failed full refresh enables 60-second fallback polling.
- While fallback is active, it replaces the regular reconciliation schedule.
- Disabling polling stops scheduled and reconnect refreshes; push remains active.
- Unload and shutdown cancel owned tasks, remove timers and close connections.

## State handling

Partial reports preserve omitted/null values and unchanged array positions.
Unknown enum codes do not replace existing values. Reports with timestamps older
than the current vehicle snapshot are ignored. Retained reports are acknowledged
without being applied as new state changes.

Dated MQTT values are retained per field until a full snapshot reaches the same
or a newer timestamp. Reports arriving during a full fetch are also replayed
against its result. Undated reports follow arrival order. A connection-only push
updates online status without advancing the timestamp of the vehicle telemetry.

EU and Asia use the same normalizer. EU HTTPS snapshots can supply fields absent
from MQTT reports; an Asia MQTT snapshot cannot fill a translation missing from
the shared parser. The battery-preheating plan keeps its separate HTTPS request.
Existing vehicle-control transport and its status confirmation are unchanged.

## Mappings and diagnostics

[MQTT_REMAINING.md](MQTT_REMAINING.md) lists unresolved fields, partial mappings
and enabled interpretations that still need confirmation. A supported mapping
does not mean the vehicle sends that field after every change.

Diagnostics contain connection/fallback state, refresh intervals, report counts
and timing per subscription. Counters reset when the connection is rebuilt.
