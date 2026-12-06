# Security

The integration only reads from your devices and never writes to them. Modbus TCP
itself has no password and no encryption, so keep the inverter, the WiNet-S dongle,
the wallbox and the iHomeManager inside your local network and never forward their
Modbus ports to the internet.

The wallbox's TLS port uses a certificate that is the same on every device, so it
cannot be verified; the integration uses TLS there only to hide the traffic.

## Reporting a vulnerability

Please do not open a public issue. Use *Security → Report a vulnerability* on the
GitHub page of this repository to report it privately.
