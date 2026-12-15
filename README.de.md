# Sungrow LAN für Home Assistant

[![Validate](https://github.com/VierNeunStein/ha-sungrow-lan/actions/workflows/validate.yml/badge.svg)](https://github.com/VierNeunStein/ha-sungrow-lan/actions/workflows/validate.yml)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**English:** [README.md](README.md)

Eine lokale Home-Assistant-Integration, die **nur liest**: für Sungrow-Hybrid- und
-String-Wechselrichter, die daran angeschlossenen Batterien, Sungrow-AC-Wallboxen und
den Sungrow iHomeManager. Sie spricht Modbus TCP direkt mit dem WiNet-S-Dongle des
Wechselrichters (oder seinem LAN-Anschluss), mit der Wallbox und mit dem
iHomeManager. Keine Cloud, kein iSolarCloud-Konto, kein YAML.

- **Nur lesen, von Grund auf.** Die Integration schickt ausschließlich
  Modbus-*Lese*-Anfragen (Funktionscodes 3 und 4). Sie hat keine Schalter,
  Zahlenfelder, Auswahllisten, Tasten oder Aktionen und kann deshalb keine
  Einstellung deiner Anlage ändern, auch nicht aus Versehen.
- **Findet selbst heraus, was du hast.** Das Modell wird aus dem Gerätetyp-Register
  gelesen; welche Teile antworten (Batterie, Netzzähler, Zahl der MPP-Tracker,
  Phasen, Wallbox), erkennt sie an den Antworten des Geräts.
- **Schonend für den WiNet-S.** Eine Verbindung pro Gerät, Werte in Blöcken gelesen,
  eine Pause zwischen den Anfragen und eine wachsende Wartezeit, wenn das Gerät nicht
  antwortet.
- **Saubere Energie-Sensoren** für das Energie-Dashboard, geschützt gegen die
  Aussetzer, für die WiNet-S-Dongles bekannt sind (Antworten nur aus Nullen, Zähler,
  die springen oder zurückfallen).

## Unterstützte Geräte

| Art | Modelle |
|---|---|
| Hybrid-Wechselrichter | SH-RS (SH3.0RS – SH10RS), SH-RT (SH5.0RT – SH10RT, auch -20, -V112, -V122), SH-T (SH5T – SH25T), SH-K (SH3K6, SH4K6, SH5K-20, SH5K-V13, -30-Modelle), MG5RL, MG6RL |
| String-Wechselrichter | SG-RS (SG3.0RS – SG10RS), SG-RT (SG3.0RT – SG20RT), SG-KTL / SG-KTL-M, SG-CX (SG30CX – SG110CX), SG-HX (SG250HX – SG350HX) |
| Batterien | Jede Batterie an einem Hybrid-Wechselrichter (zum Beispiel SBR, SBH); ihre Werte werden über den Wechselrichter gelesen |
| Wallboxen | AC011E-01, AC22E-01, AC007-00: hinter dem WiNet-S des Wechselrichters oder unter eigener Adresse |
| Energiemanager | iHomeManager |

Ein Hybrid-Wechselrichter mit unbekanntem Typcode aus dem Sungrow-Hybrid-Bereich wird
trotzdem eingerichtet, als „Sungrow hybrid inverter (type 0x…)“. Bitte eröffne dann
ein Issue mit seinen Diagnosedaten, damit er seinen richtigen Namen bekommt.

Seit Dezember 2026 im täglichen Einsatz an einem echten SH10RT-20 mit WiNet-S2-Dongle,
Batterie und iHomeManager. Alle anderen Modelle sind gegen simulierte Geräte
getestet, die nach den veröffentlichten Registerlisten nachgebaut sind; die Liste der
Hybrid-Modelle ist dieselbe wie im verbreiteten YAML-Paket der Community.
Rückmeldungen zu anderen Modellen sind sehr willkommen.

## Installation

### Marketplace (Home Assistant 2026.11 und neuer) oder HACS

Solange die Integration noch nicht in der Standardliste ist, als benutzerdefiniertes
Repository hinzufügen:

- **Marketplace:** **Einstellungen → Marketplace**, Menü (drei Punkte) → **Über Link
  hinzufügen** (englisch *Add from link*), `https://github.com/VierNeunStein/ha-sungrow-lan` eingeben.
- **HACS (Home Assistant 2026.10 und älter):** Menü (drei Punkte) →
  **Benutzerdefinierte Repositories**, `https://github.com/VierNeunStein/ha-sungrow-lan`
  mit dem Typ **Integration** hinzufügen.

Dann nach **Sungrow LAN** suchen, installieren und Home Assistant neu starten.

### Von Hand

`custom_components/sungrow_lan` in den Ordner `custom_components` deiner
Home-Assistant-Konfiguration kopieren und Home Assistant neu starten.

## Einrichtung

**Einstellungen → Geräte & Dienste → Integration hinzufügen → Sungrow LAN**, dann
auswählen, was hinzugefügt werden soll:

| Gerät | Adresse | Port | Unit-ID |
|---|---|---|---|
| Wechselrichter | der WiNet-S-Dongle oder der LAN-Anschluss des Wechselrichters | 502 | 1 |
| iHomeManager | der iHomeManager | 503 oder 504 (ohne SSL) | 247 |
| Wallbox allein | die Wallbox | 516 (TLS) | 248 |

- **Wallbox am Wechselrichter:** Beim Hinzufügen des Wechselrichters *Nach einer
  Sungrow-Wallbox am Wechselrichter suchen* anhaken. Die Wallbox wird dann über
  dieselbe Verbindung gelesen (es werden die Units 3, 2 und 4 probiert) und als Gerät
  angezeigt, das über den Wechselrichter verbunden ist.
- **iHomeManager:** Sein Modbus-Server muss zuerst eingeschaltet werden
  (Einstellungen des iHomeManagers, Weiterleitungskanal, ohne SSL). Das geht nur mit
  einer Installateur-Berechtigung in der iSolarCloud-App; meist muss das also dein
  Installateur (oder dessen Support aus der Ferne) für dich erledigen. Solange es aus
  ist, nimmt der iHomeManager die Verbindung an und trennt sie sofort wieder.
  - **Port 502 ist oft verschlüsselt (SSL):** Der iHomeManager spricht darüber mit
    dem Wechselrichter. Lass dir einen unverschlüsselten Port freischalten, meist 503
    oder 504, und trag diesen ein. Jeder Port nimmt nur eine Verbindung an, ein
    anderes Programm kann also den anderen Port nutzen.
  - Das Protokoll des iHomeManagers verlangt eine Sekunde Pause zwischen zwei
    Anfragen; ein Lesedurchgang dauert deshalb etwa sieben Sekunden.
- **Optionen:** wie oft die Geräte gelesen werden, 10 bis 300 Sekunden (Standard 15).
- **Neu konfigurieren:** Die Adresse eines Geräts lässt sich später ändern; die
  Integration prüft, dass dort dasselbe Gerät antwortet.

## Energie-Dashboard

| Energie-Dashboard | Sensor |
|---|---|
| Solarproduktion | *PV-Erzeugung gesamt* |
| Netzbezug | *Netzbezug gesamt* |
| Netzeinspeisung | *Netzeinspeisung gesamt* |
| Batterie: hineingeladene Energie | *Batterie geladen gesamt* |
| Batterie: entnommene Energie | *Batterie entladen gesamt* |
| Einzelnes Gerät (Wallbox) | *Geladene Energie gesamt* der Wallbox |

Alle sind `kWh`-Sensoren mit der Zustandsklasse `total_increasing`. Ein
Gesamtzähler läuft nie rückwärts: Ein Wert, der unplausibel fällt oder springt, wird
ignoriert, bis er sich bestätigt, und der letzte Wert übersteht einen Neustart.

Leistungs-Sensoren verwenden die Vorzeichen des Energie-Dashboards:

- *Netzleistung*: positiv beim Bezug, negativ bei Einspeisung;
- *Batterieleistung*: positiv beim Entladen, negativ beim Laden;
- *Netzbezugsleistung* / *Einspeiseleistung* und *Batterie-Ladeleistung* /
  *Batterie-Entladeleistung* sind dieselben Werte, aufgeteilt in zwei Sensoren, die
  nie negativ werden.

**Wem gehört der Netzzähler?** Ohne iHomeManager (der Normalfall) hängt der
Netzzähler am Wechselrichter, und der Wechselrichter bekommt die Netz-Entitäten.
Wenn ein iHomeManager deine Anlage steuert, gehört der Netzzähler ihm, und der
Wechselrichter meldet keine Netzwerte. Der
Wechselrichter bekommt dann keine Netz-Entitäten; füge den iHomeManager hinzu und
nimm die Netzwerte von dort. Die Netzleistung des iHomeManagers wird wie in anderen
Projekten als positiv beim Bezug gelesen; bitte melde dich, wenn deine Werte das
umgekehrte Vorzeichen haben.

**Hausverbrauch gesamt.** Der iHomeManager zählt keine Energie fürs Haus. Deshalb
bekommt er einen *Hausverbrauch gesamt*, der seine Netzzähler mit den Zählern der
ebenfalls hinzugefügten Wechselrichter verrechnet: PV + Netzbezug + Batterie-Entladung -
Batterie-Ladung - Einspeisung, so wie das Energie-Dashboard. Die Zähler haben zu
verschiedenen Zeiten angefangen, die Zahl selbst sagt also wenig; um wie viel sie
wächst, ist der Verbrauch des Hauses (zum Beispiel in einer Statistik-Karte mit der
Änderung pro Tag). Dafür wird nichts zusätzlich von den Geräten gelesen, und solange ein
Wechselrichter nicht antwortet, hat er keinen Wert.

## Nur lesen: was das heißt

- Der Modbus-Client dieser Integration kennt nur die beiden Lesefunktionen; eine
  Anfrage mit einem anderen Funktionscode lehnt schon der Code selbst ab, und die
  Tests prüfen, dass nie etwas anderes gesendet wird.
- Einstellungen wie der EMS-Modus, die Ladestand-Grenzen oder die
  Einspeisebegrenzung werden als Sensoren angezeigt (einige davon als
  Diagnose-Entitäten). Sie lassen sich in Automationen und Dashboards nutzen, aber
  nicht ändern.
- Die Anlage steuern (Zwangsladen, Einspeisegrenzen, Laden starten) gehört bewusst
  nicht zu dieser Integration.

## Gut zu wissen

- **Nur wenige Verbindungen.** WiNet-S-Dongles nehmen nur wenige
  Modbus-TCP-Verbindungen gleichzeitig an, und ein iHomeManager oder andere Programme
  belegen vielleicht schon welche. Liest ein zweites Programm denselben Dongle, trennt
  der Dongle oft eine der Verbindungen. Lies jeden Dongle deshalb nur mit einem
  Programm: Ersetze die andere Integration oder das YAML-Paket, oder schalte einen
  Modbus-TCP-Proxy dazwischen, der alle Anfragen über eine einzige Verbindung schickt.
- **Teile, die später auftauchen** (eine Batterie nach einem Firmware-Update, ein
  dritter MPP-Tracker, der nur bei Tageslicht antwortet), bekommen ihre Entitäten
  automatisch: Der Eintrag lädt sich selbst neu.
- **Werte, die es nicht gibt** (keine Batterie, kein Zähler), bekommen gar keine
  Entitäten statt solcher, die immer null zeigen.
- **Diagnose:** Auf der Geräteseite liefert **Diagnosedaten herunterladen**, was das
  Gerät geantwortet hat, ohne seine Adresse und Seriennummer. Bitte an Issues
  anhängen.
- **Debug-Protokoll:** `custom_components.sungrow_lan: debug` in der
  `logger`-Konfiguration ergänzen oder auf der Seite der Integration
  **Debug-Protokollierung aktivieren** wählen.

## Fehlersuche

| Meldung | Bedeutung |
|---|---|
| *Keine Antwort vom Gerät* | Falsche Adresse oder falscher Port, Modbus nicht eingeschaltet (iHomeManager: kann nur dein Installateur einschalten) oder das Gerät nimmt keine weitere Verbindung an (siehe oben). |
| *Es hat etwas geantwortet, aber nicht das erwartete Sungrow-Gerät* | Unit-ID und die gewählte Geräteart prüfen. |
| *Hinter dem Wechselrichter hat keine Sungrow-Wallbox geantwortet* | Keine Wallbox an den Units 3, 2 oder 4; Haken wegnehmen, um nur den Wechselrichter hinzuzufügen. |
| *Unter … antwortet ein anderes Gerät* | Die Adresse gehört jetzt einem anderen Gerät (zum Beispiel nach einer neuen DHCP-Zuteilung): mit **Neu konfigurieren** ändern. |
| *Warte … Sekunden bis zum nächsten Versuch* | Das Gerät hat nicht geantwortet; die Integration wartet nach jedem Fehlversuch etwas länger (bis zu 90 Sekunden). |

## Dank und Quellen

Der Code dieser Integration ist neu geschrieben; aus anderen Projekten wurde kein Code
übernommen. Registeradressen, Skalierungen und das Verhalten des WiNet-S wurden mit
diesen Projekten abgeglichen, vielen Dank an ihre Autoren:

- [mkaiser/Sungrow-SHx-Inverter-Modbus-Home-Assistant](https://github.com/mkaiser/Sungrow-SHx-Inverter-Modbus-Home-Assistant)
  (MIT): das YAML-Paket für Hybrid- und String-Wechselrichter sowie die
  Register-Bibliothek und die Notizen zum Verhalten des WiNet-S im Branch
  `proper-ha-integration`.
- [Louisbertelsmann/Sungrow-Wallbox-Modbus-HomeAssistant](https://github.com/Louisbertelsmann/Sungrow-Wallbox-Modbus-HomeAssistant),
  aufbauend auf [SunnyCrockett/Sungrow-Wallbox-Modbus-HomeAssistant](https://github.com/SunnyCrockett/Sungrow-Wallbox-Modbus-HomeAssistant):
  die Wallbox-Register (verwendet wurden nur die Register-Fakten).
- [Maximo101/sungrow_ems](https://github.com/Maximo101/sungrow_ems) (MIT): die
  Register des iHomeManagers.
- [TCzerny/ha-modbus-manager](https://github.com/TCzerny/ha-modbus-manager) (MIT) und
  die Sungrow-Vorlagen von [evcc](https://github.com/evcc-io/evcc) (MIT): weitere
  Abgleiche.

## Haftungsausschluss

Dieses Projekt steht in keiner Verbindung zu Sungrow und wird von Sungrow weder
unterstützt noch empfohlen. „Sungrow“, „iSolarCloud“ und „WiNet“ sind Marken ihres
Inhabers. Nutzung auf eigene Gefahr.

## Lizenz

[MIT](LICENSE)
