**Deutsch** · [English](how-it-works.md)

# So funktioniert es

Diese Seite erklärt, wie die Regelung arbeitet, was sie gebracht hat und welche Probleme dabei nacheinander zu lösen waren. Alle Zahlen stammen von einer MSZ-LN25 aus dem Dezember 2026, wenn nichts anderes dabeisteht. Andere Geräte weichen ab, dafür gibt es den Messlauf.

## Die Idee

Eine Klima fragt normalerweise nur: Ist es zu warm oder zu kalt? Diese Regelung fragt zuerst: **Wie viel Watt braucht der Raum gerade?** Dann sorgt sie dafür, dass die Klima genau so viel leistet.

![Einmal pro Minute: Aus Raumtemperatur, Sollwert und Außentemperatur entsteht eine Zielleistung. Sie wird mit der gemessenen Leistung verglichen, daraus entstehen gemeldete Temperatur und Lüfterstufe](images/loop.de.png)

Einmal pro Minute passiert Folgendes:

1. **Wie viel Wärme?** Die Heizkurve sagt, was bei dieser Außentemperatur ungefähr nötig ist. Ist der Raum zu kalt, kommt etwas dazu, ist er zu warm, geht etwas weg. Steigt oder fällt er schon, wird das berücksichtigt. Ein langsamer Ausgleich lernt, was die Heizkurve nicht trifft.
2. **Vergleichen.** Zieht die Klima weniger als das Ziel, meldet die Regelung „etwas zu kalt“. Zieht sie mehr, meldet sie „passt“ oder „zu warm“. Außerdem wählt sie die Lüfterstufe.

**Ein Beispiel:** Der Raum ist 0,2 K zu kalt, draußen sind es 6 °C. Die Heizkurve sagt 163 W, der kühle Raum bringt 70 W dazu, das Ziel ist also rund 230 W. Zieht die Klima 180 W, meldet die Regelung „0,5 K zu kalt“, und die Leistung steigt um etwa 6 W pro Minute. Kurz vor 230 W wechselt sie zwischen „zu kalt“ und „passt“ und hält die Leistung damit dort.

![Zweieinhalb Stunden: Die gemessene Leistung folgt der Zielleistung, während die gemeldete Temperatur in halben Grad wechselt](images/at-work.de.png)

## Vorher und nachher

![Zeit höchstens 0,2 K neben dem Sollwert: vorher 69 %, nachher 88 %](images/result.de.png)

Auch „vorher“ stand nicht still: In diesen Wochen kamen nach und nach eine Glättung, der Trend, eine einfache Regel für den Lüfter und Pausen bei zu warmem Raum dazu. Geregelt wurde aber nur nach Temperaturen, nicht nach der Leistung. Am meisten bringt die neue Regelung bei mildem Wetter, denn dort ist die Mindestleistung der Klima das Problem.

![Raumtemperatur an einem Tag vorher und einem Tag nachher](images/day.de.png)

Das sind mittlere Tage, nicht der beste und der schlechteste. Der scharfe Knick in der oberen Kurve ist sehr wahrscheinlich ein geöffnetes Fenster.

So wurde gemessen: jede Minute mit 5 bis 12 °C außen und 21 °C Sollwert, Lüften eingeschlossen. Vorher 207 Stunden, nachher 127 Stunden, alles im November und Dezember 2026. Die Raumtemperatur ist ein gewichtetes Mittel mehrerer Fühler. Mit dem Wert, nach dem die Regelung selbst arbeitet, fällt die Verbesserung größer aus (51 auf 78 %), wir nennen deshalb die kleinere. Das Wetter war nicht gleich, darum ist das Diagramm nach Außentemperatur aufgeteilt.

## Die Probleme, eins nach dem anderen

Gelöst haben wir sie nicht auf einmal, sondern nach und nach. „Vorher“ und „nachher“ beziehen sich hier auf die jeweilige Änderung, „vorher“ kann also auch eine frühe Fassung dieser Regelung sein.

### Problem 1: Die gemeldete Temperatur bestimmt nicht die Leistung

Man erwartet, dass „0,5 K zu kalt“ etwas mehr Leistung bedeutet. So ist es nicht. Der Abstand zum Sollwert bestimmt, wie schnell sich die Leistung **ändert**.

![Änderung der Leistung pro Minute: +6,3 W bei 0,5 K zu kalt, −5,7 W genau am Sollwert, −6,3 W bei 0,5 K zu warm](images/integrator.de.png)

Bleibt der Raum leicht zu kalt, steigt die Leistung also eine Stunde lang weiter, obwohl längst genug Wärme unterwegs ist. Danach wird es zu warm, und das Spiel beginnt in die andere Richtung.

**Lösung:** die Leistung messen. Dann weiß die Regelung, wann sie aufhören muss.

### Problem 2: Es gibt nur halbe Grad

Die Klima kennt nur Schritte von 0,5 K. Der Wert, der die Leistung hält, liegt dazwischen, bei etwa 0,27 K zu kalt.

**Lösung:** Die Regelung wechselt zwischen den Schritten, ähnlich wie man eine Lampe durch schnelles Schalten dimmt. Den passenden Wert lernt sie langsam mit.

### Problem 3: Am Minimum läuft sie weiter, bis es 1,5 K zu warm ist

Mit externem Fühler geht die Klima am Sollwert auf ihre kleinste Leistung, schaltet aber nicht ab. Das tut sie erst, wenn sie etwa 1,5 K zu warm sieht. Nutzer anderer Modelle [berichten dasselbe](https://github.com/MitsubishiCN105ESPHome/MitsubishiCN105ESPHome/discussions/354).

**Lösung:** Zum Drosseln meldet die Regelung nie mehr als +1,0 K. Soll die Klima wirklich ausgehen, meldet sie +2 K.

### Problem 4: Die kleinste Leistung hängt am Lüfter

Das war die wichtigste Erkenntnis.

![Tiefste dauerhafte Leistung: auto Stufe 1 108 W, auto Stufe 2 180 W, medium 165 W. Bedarf bei 8 °C außen: 141 W](images/minimum.de.png)

Auf *medium* kommt man mit keiner gemeldeten Temperatur unter 165 W. An einem milden Tag braucht der Raum weniger. Er wird also zu warm, bis die Klima abschaltet, kühlt aus, und alles beginnt von vorn.

**Lösung:** Die Regelung schaltet auch den Lüfter. Wenig Bedarf: *auto*. Mehr Bedarf: *medium*. Dazwischen bleibt sie, wo sie ist.

### Problem 5: Auf Stufe 2 hängen geblieben

Nach dem Wechsel auf *auto* blieb die Klima oft bei rund 180 W auf Stufe 2, selbst bei 0,5 K zu warm. Auf Stufe 1 ging sie erst, wenn sie +1,0 K sah, in 17 von 17 Fällen. Vorher geschah das nur zufällig.

**Lösung:** ein Anstoß. Bei wenig Bedarf meldet die Regelung auf Stufe 2 für ein paar Minuten +1,0 K.

![Stufe 1 binnen 15 Minuten: vorher 5 von 14 Wechseln, nachher 16 von 17](images/stuck.de.png)

Zwei Wechsel nach der Änderung fehlen im Bild, weil der Raum dort mehr Wärme brauchte, als Stufe 1 liefert.

### Problem 6: Auf leisem Lüfter wärmt dieselbe Leistung weniger

Auf *auto* kühlte der Raum bei einer Leistung aus, die auf *medium* gereicht hatte. Wir schätzen 20 bis 30 % weniger Wirkung. Die Regelung wusste das nicht und wechselte den Lüfter 27-mal an einem Tag.

**Lösung:** Auf leisem Lüfter wird die Zielleistung erhöht, normalerweise um den Faktor 1,3.

![Lüfterstufe über 24 Stunden: vorher 27 Wechsel, nachher keiner](images/fan-flips.de.png)

In den vier Tagen danach waren es 0, 2, 8 und 0 Wechsel. Die 8 fielen auf einen Tag mit mehreren anderen Anpassungen.

### Problem 7: Lüfterwechsel unter Last schaltet die Klima ab

Drei von drei Wechseln bei 620 bis 1020 W ließen die Klima ausgehen.

**Lösung:** Der Lüfter wird nur bei kleiner Leistung gewechselt, nicht beim Abtauen und erst, wenn die laufende Stufe fünf Minuten unverändert ist.

### Problem 8: Nach dem Wechsel auf leise noch 10 bis 14 Minuten laut

Sieht die Klima direkt nach dem Wechsel „zu kalt“, bleibt der Lüfter auf Stufe 3.

**Lösung:** Die Regelung meldet erst wieder „zu kalt“, wenn der Lüfter leiser geworden ist, spätestens nach zehn Minuten. Ist der Raum wirklich kalt, gilt das nicht.

### Problem 9: Zu viel Leistung nach dem Abtauen

Nach dem Abtauen läuft die Klima auf 600 bis 1000 W hoch, vor allem wenn sie „zu kalt“ sieht.

**Lösung:** Fünf Minuten lang meldet die Regelung nie „zu kalt“ und bremst früh.

![Leistung nach dem Abtauen: drei Fälle vorher, einer nachher](images/defrost.de.png)

Die Fälle sind nicht ganz vergleichbar, beim längsten war der Raum vom Lüften stark ausgekühlt. Mit der neuen Regelung gab es bisher erst ein Abtauen, hier fehlt also noch Erfahrung.

### Problem 10: Der langsame Ausgleich lief davon

Lief die Klima schon auf kleinster Leistung und der Raum war trotzdem zu warm, zählte der Ausgleich immer weiter nach unten. Stunden später fehlte nachts Leistung.

**Lösung:** Am Minimum bleibt der Ausgleich stehen.

### Problem 11: Ganz aus ist unangenehm

In der Testwohnung wurden volle Pausen als unangenehm empfunden.

**Lösung:** Erst wird gedrosselt. Ganz aus geht die Klima nur, wenn der Raum trotzdem zu warm wird, normalerweise nur über 5 °C außen.

### Problem 12: Ein Raumfühler fällt aus

In der ersten Fassung verschwand die gemeldete Temperatur, sobald der Raumfühler ausfiel. Die Klima nahm dann ihren eigenen Fühler. Der zeigte in einer Nacht rund 3 K mehr als der Raum, und sie hörte für etwa zwölf Minuten auf zu heizen. Der Fühler war dabei gar nicht kaputt: Eingetragen war ein Vorlagen-Sensor, und der meldet gleichbleibende Werte nicht neu.

**Lösung:** Ein Ausfall wird weiter erkannt und gemeldet, die Klima wird aber nicht mehr allein gelassen.

- **Ausgefallen** ist ein Fühler, der 15 Minuten nicht erreichbar ist oder drei Stunden nichts gemeldet hat. Ein hängender Fühler und ein wirklich gleichbleibender Wert sehen von außen gleich aus, deshalb werden beide gleich behandelt.
- **Es gibt einen zweiten Fühler:** Er übernimmt allein. Die Regelung merkt sich laufend, wie weit die beiden üblicherweise auseinanderliegen, und rechnet das ein. Sonst sähe ein kühlerer Flur wie ein plötzlicher Temperatursturz aus.
- **Es gibt keine Raumtemperatur mehr:** Heizkurve und gelernter Ausgleich bestimmen die Leistung, der Ausgleich lernt so lange nicht weiter. In der Simulation blieb der Raum so zwölf Stunden lang höchstens 1 K neben dem Soll, auch wenn die Heizkurve 20 % daneben lag und sich das Wetter um 6 K änderte. Sonne und Lüften sind darin nicht enthalten. Nach zwölf Stunden, oder wenn auch die Außentemperatur seit einer Stunde fehlt, benutzt die Klima ihren eigenen Fühler.

## Woher die Startwerte kommen

Jede Wohnung ist anders. Der Assistent fragt deshalb nach Heizleistung, Fläche, Dämmung und anderen Heizungen und schätzt daraus Mindestleistung, Heizkurve und Regelstärke. Leere Felder zählen als 3,2 kW, 80 m², mittlere Dämmung und keine andere Heizung. Das sind grobe Regeln. Der Messlauf und *Heizkurve aus Verlauf* ersetzen sie durch gemessene Werte. Einzelheiten stehen auf der [englischen Seite](how-it-works.md#where-the-start-values-come-from).

## Stand

- Höchstens 0,2 K neben dem Sollwert: 69 → 88 % der Zeit, gut fünf milde Tage, ein Gerät, eine Wohnung.
- Keine messbare Energieersparnis.
- Die interne Leistungsmessung als einzige Quelle ist erst seit Kurzem im Einsatz.
- In echt noch nicht erprobt: Frost, andere Modelle.
