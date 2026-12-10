# Sauter thermostat

Personal Home Assistant integration for Sauter heaters connected through
Cozytouch. It sits on top of the official Overkiz integration.

In auto mode, the Overkiz slider sets a temporary override of the setpoint the
heater is currently applying. Here the slider sets the **comfort temperature**,
the one shown on the heater, and the heater keeps handling its eco reductions.

It also shows the setpoint the heater is applying right now, in the more-info
dialog and as a card feature. A `sauter_thermostat.refresh` action asks the
heaters to report their state, as changes made on a heater are not pushed.

## Installation

1. In the Marketplace, add `https://github.com/a-legrand/ha-sauter-thermostat`
   as a custom repository of type *Integration*, then install it.
2. Declare the thermostats and the hourly refresh, see
   [`example.yaml`](example.yaml). Do not refresh more often: Cozytouch answers
   "Too many requests".
3. Restart Home Assistant, also after any change to the code or the thermostats.

Card:

```yaml
type: thermostat
entity: climate.chauffage_chambre
features:
  - type: custom:sauter-internal-setpoint
```
