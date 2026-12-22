# Jullie eigen foto's

Maak per hike een map en zet de foto's erin (JPG, PNG, WEBP of iPhone-HEIC):

```
photos/
  oeschinensee/            ← mapnaam uit agent/hikes.json: de info staat er al
    IMG_1234.jpg
  lunersee-augustus-2023/  ← nieuwe hike: voeg info.txt toe
    info.txt
    IMG_5678.HEIC
```

Voorbeeld `info.txt`:

```
naam: Lünersee rondje
land: Oostenrijk
regio: Brandnertal, Vorarlberg
niveau: makkelijk
seizoen: juni tot oktober
notities: Gedaan in augustus 2023 met z'n tweeën. Vroeg vertrekken, dan is het rustig.
```

- De agent geeft hikes met jullie eigen foto's voorrang en schrijft dan in de wij-vorm.
- Bij de notities mag je persoonlijke tips kwijt; de agent verzint er zelf niets bij.
- Foto's worden automatisch bijgesneden naar 4:5 (1080×1350), het formaat dat in de feed het meeste ruimte krijgt.
- Gebruik mapnamen zonder spaties (bv. `seealpsee-2024`).
- Let op: deze map staat in een publieke repo, zet er dus geen foto's in die je niet openbaar wilt hebben.
