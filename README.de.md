[English](README.md) · **Deutsch**

# Split Power Control

![Eine lächelnde Klima wärmt eine schlafende Katze, während es draußen schneit](docs/images/banner.png)

[![Release](https://img.shields.io/github/v/release/andygeedot/ha-split-power-control?include_prereleases)](https://github.com/andygeedot/ha-split-power-control/releases)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.10%2B-41BDF5?logo=homeassistant&logoColor=white)](https://www.home-assistant.io)
[![Validate](https://github.com/andygeedot/ha-split-power-control/actions/workflows/validate.yml/badge.svg)](https://github.com/andygeedot/ha-split-power-control/actions/workflows/validate.yml)
[![Lizenz](https://img.shields.io/github/license/andygeedot/ha-split-power-control)](LICENSE)

<a href="https://ko-fi.com/andygeedot"><img src="docs/images/coffee.de.png" alt="Kaffee spendieren auf Ko-fi" width="200"></a>

**Hält die Raumtemperatur gleichmäßig, indem es die Heizleistung einer Mitsubishi-Split-Klima regelt und nicht nur den Sollwert.** Eine Home-Assistant-Integration für Geräte, die über [homeassistant-mitsubishi](https://github.com/pymitsubishi/homeassistant-mitsubishi) oder [ESPHome CN105](https://github.com/MitsubishiCN105ESPHome/MitsubishiCN105ESPHome) angebunden sind.

> [!WARNING]
> **Das ist eine Beta.** Das Regelverfahren wurde an **einem** Gerät (MSZ-LN25) in **einer** Wohnung entwickelt und getestet. Echten Frost hat es noch nicht erlebt. Die Integration drumherum ist neu. Behalte deine Klima in den ersten Tagen im Blick. Nach der Einrichtung ist der Schalter aus, du kannst dir die Werte also erst in Ruhe ansehen.

## Was es macht

Mitsubishi-Geräten kann man die Raumtemperatur von außen vorgeben („Remote Temperature“). Reicht man einfach einen guten Raumfühler durch, laufen viele Geräte mit Mindestleistung weiter, bis der Raum etwa 1,5 K zu warm ist, und schalten dann ab. An milden Tagen ergibt das ein langsames Auf und Ab.

Diese Integration arbeitet in zwei Schritten, einmal pro Minute:

![Schaubild der Regelung](docs/images/loop.de.png)

1. **Raum → Leistung.** Aus Raumtemperatur, Sollwert und Außentemperatur berechnet sie, wie viel Watt gerade nötig sind.
2. **Leistung → gemeldete Temperatur.** Sie vergleicht das mit der gemessenen Leistung und meldet der Klima eine etwas höhere oder niedrigere Raumtemperatur, sodass sie auf diese Leistung geht und dort bleibt.

Außerdem **schaltet sie den Lüfter** zwischen einer leisen und einer stärkeren Stufe um. Das war entscheidend: Die Mindestleistung hängt am Lüfter, und allein über die Temperatur kommt man nicht darunter. [So funktioniert es](docs/how-it-works.de.md) zeigt mit Diagrammen, auf welche Probleme wir gestoßen sind und wie wir sie gelöst haben.

**Ergebnis am Testgerät:** Der Raum lag 88 % statt 69 % der Zeit höchstens 0,2 K neben dem Sollwert. Grundlage sind gut fünf milde Tage (5 bis 12 °C), das ist kein Versprechen für andere Wohnungen. Eine Energieersparnis konnten wir **nicht** messen.

![Anteil der Zeit höchstens 0,2 K neben dem Sollwert, vorher und nachher](docs/images/result.de.png)

## Was du brauchst

| | |
|---|---|
| Gerät | Mitsubishi-Electric-Split-Klima im **Heizbetrieb**, **ein Innengerät je Außengerät**. Multisplit und Kühlen werden nicht unterstützt. |
| Anbindung | homeassistant-mitsubishi mit Temperaturquelle *Remote* oder ESPHome CN105. MELCloud reicht nicht, darüber lässt sich keine Raumtemperatur vorgeben. |
| Leistung | Messwert der Klima oder eine messende Steckdose bzw. ein Zähler für das Außengerät, mindestens jede Minute aktuell |
| Raumtemperatur | Ein Fühler im Raum, nicht im Luftstrom. Möglichst der Fühler direkt, kein Vorlagen-Sensor (Template). Ein zweiter Fühler ist möglich und springt ein, wenn der erste ausfällt. |
| Außentemperatur | Von der Klima oder einem anderen Sensor |
| Lüfterstufe (empfohlen) | *Power mode* (homeassistant-mitsubishi) oder `stage_sensor` (ESPHome) |
| Home Assistant | ab 2026.10 |

Manche Geräte melden immer 0 W ([Issue 54](https://github.com/pymitsubishi/homeassistant-mitsubishi/issues/54)). Sie brauchen eine messende Steckdose oder einen Zähler. Am Testgerät lag die interne Messung 2 % neben der Steckdose, kam aber rund 55 Sekunden später. Das Regelverfahren lief bisher nur mit der Steckdose. Mit der internen Messung ist es nur in der Simulation getestet.

## Installation

1. HACS → drei Punkte → *Benutzerdefinierte Repositories* → `https://github.com/andygeedot/ha-split-power-control` als *Integration* hinzufügen.
2. **Split Power Control** installieren und Home Assistant neu starten.
3. *Einstellungen → Geräte & Dienste → Integration hinzufügen → Split Power Control*.

Der Assistent fragt nach der Klima, schlägt die passenden Sensoren vor und stellt dann vier freiwillige Fragen zu deinem Zuhause: Heizleistung des Geräts, beheizte Fläche, Dämmung und andere Heizungen. **Du kannst alle leer lassen.** Dann gelten Annahmen, und der Assistent zeigt dir, welche.

### Ausgabe verbinden

Die Integration legt den Sensor **Gemeldete Temperatur** an. Deine Klima muss ihn als Raumtemperatur benutzen:

- **homeassistant-mitsubishi:** In den Optionen *Enable experimental features* einschalten und den Sensor als *External Temperature Sensor* wählen. Danach die Entität *Temperature Source* auf *Remote* stellen.
- **ESPHome CN105:**
  ```yaml
  sensor:
    - platform: homeassistant
      id: remote_temp
      entity_id: sensor.DEINE_KLIMA_gemeldete_temperatur
      internal: true

  climate:
    - platform: cn105
      # ... deine Einstellungen ...
      remote_temperature_source:
        sensor_id: remote_temp
      remote_temperature_timeout: 30min
  ```

Solange der Schalter aus ist, gibt der Sensor die echte Raumtemperatur weiter, gerundet auf halbe Grad.

### Die ersten Tage

1. Lass **Regelung** ein paar Stunden aus. *Status* sollte „Rechnet nur mit“ zeigen und *Zielleistung* plausibel aussehen.
2. Schalte **Regelung** ein.
3. Liegt der Raum nahe am Soll und hat es draußen zwischen −3 und 14 °C, drücke **Messlauf starten**. Er dauert bis zu vier Stunden, misst Mindestleistung und Reaktion deiner Klima und ersetzt die Annahmen. Er meldet nie mehr als 1 K zu warm. **Er stellt den Lüfter auch dann um, wenn der Schalter „Regelung“ aus ist.** Starte ihn nicht, solange eine andere Automation die Klima steuert.
4. Drücke nach einer Woche oder später **Heizkurve aus Verlauf**. Dafür müssen die Außentemperaturen um mindestens 5 K geschwankt haben.

## Entitäten

| Entität | Bedeutung |
|---|---|
| Regelung (Schalter) | Übergibt die Klima an die Regelung. Nach der Einrichtung aus. |
| Gemeldete Temperatur | Die Temperatur, die deine Klima benutzen soll |
| Zielleistung, Betriebsart | Was die Regelung gerade will |
| Status | Regelt, heizt nur nach Außentemperatur, rechnet nur mit oder warum sie nicht regeln kann. Die Attribute zeigen, ob Werte angenommen oder gemessen sind. |
| Problem | An, wenn ein Messwert fehlt, ein Raumfühler ausgefallen ist oder die Klima der gemeldeten Temperatur nicht folgt |
| Messlauf starten / abbrechen, Heizkurve aus Verlauf | Siehe oben |
| Regelstärke, Leistungsbedarf bei 4 °C | Zum Nachstellen. Schwankt der Raum, die Regelstärke senken. |

Lüfterstufen, Abschalten bei zu warmem Raum, eine Entität für die Nacht und alle Messwerte stehen in den Optionen. Änderungen wirken ohne Neustart.

## Gut zu wissen

- **Wählst du von Hand eine andere Lüfterstufe** (zum Beispiel *high*), lässt die Integration den Lüfter in Ruhe, bis du wieder eine ihrer beiden Stufen einstellst.
- **Abschalten:** Zuerst wird gedrosselt. Erst wenn der Raum trotzdem rund 0,5 K zu warm wird, schaltet sie die Klima ab, normalerweise nur über 5 °C Außentemperatur. Das lässt sich ausschalten, dann kann der Raum an milden oder sonnigen Tagen aber immer wärmer werden.
- **Fällt ein Raumfühler aus,** wird das als Problem gemeldet. Ein Ausfall liegt vor, wenn er 15 Minuten nicht erreichbar ist oder drei Stunden lang nichts gemeldet hat. Gibt es einen zweiten Fühler, übernimmt dieser allein. Ohne jede Raumtemperatur heizt die Klima bis zu zwölf Stunden nur nach der Außentemperatur weiter, danach benutzt sie ihren eigenen Fühler. In dieser Zeit gleicht nichts Sonne oder offene Fenster aus.
- **Vorlagen-Sensoren (Template)** melden gleichbleibende Werte nicht neu. Bleibt die Temperatur drei Stunden gleich, sieht das wie ein Ausfall aus. Trage deshalb den Fühler selbst ein.
- **Fällt Home Assistant aus,** bleibt die Klima mit homeassistant-mitsubishi beim zuletzt gemeldeten Wert. Im schlimmsten Fall bleibt sie aus oder heizt weiter, bis Home Assistant zurück ist. ESPHome wechselt nach `remote_temperature_timeout` auf den internen Fühler.
- **Ein Neustart von Home Assistant** kann die Klima für ein paar Minuten anhalten, weil sie kurz ihren internen Fühler benutzt.
- **Der WLAN-Adapter kann sich** mit Remote-Temperatur für 20 Minuten oder länger **aufhängen** ([Issue 47](https://github.com/pymitsubishi/homeassistant-mitsubishi/issues/47)). Die Integration meldet das als Problem, beheben kann sie es nicht.
- **MELCloud-Integration deaktivieren.** Solange sie neben homeassistant-mitsubishi lief, verwarf die Klima immer wieder kurz die Remote-Temperatur und nahm ihren internen Fühler, dadurch schaltete sie auch ab. Alle 35 Fälle in sechs Tagen kamen 90 bis 120 Sekunden nach einer MELCloud-Abfrage. Nach dem Deaktivieren trat das in den folgenden Kontrollen nicht mehr auf. Die Verbindung der Klima zur MELCloud-App konnte bleiben.

## Hilfe und Rückmeldungen

Erfahrungen mit anderen Geräten und Wohnungen sind sehr willkommen, auch wenn es nicht klappt. Bitte eröffne ein [Issue](https://github.com/andygeedot/ha-split-power-control/issues) und hänge die Diagnosedatei an (Geräteseite → drei Punkte → *Diagnose herunterladen*). Sie enthält keine Entitätsnamen.

Du nutzt einen KI-Agenten für Home Assistant? Gib ihm die [Einrichtungsanleitung für Agenten](docs/agent-setup.md).

## Verwandte Projekte

- [ha-heatpump-pid](https://github.com/bencatkinson/ha-heatpump-pid) ist am nächsten dran. Die „effort strategy“ regelt ebenfalls nach gemessener Leistung, verschiebt dafür aber den Sollwert.
- [Climate Cruise PID](https://github.com/ThomasRobertFr/homeassistant_climate_cruise_pid), [SteadyRoom](https://github.com/b80k/steadyroom) und [Climate Optimizer](https://github.com/jasongill/ha-climate-optimizer) arbeiten mit einem externen Raumfühler, auch bei anderen Marken.

## Lizenz

[MIT](LICENSE). Nicht mit Mitsubishi Electric verbunden. Benutzung auf eigene Gefahr.
