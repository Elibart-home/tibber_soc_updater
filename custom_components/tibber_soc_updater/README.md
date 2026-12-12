# Tibber SOC Updater voor Home Assistant

Met deze integratie stel je de acculading (SoC) van een handmatig toegevoegde auto in Tibber in en wissel je welke auto je Tibber-lader gebruikt. Het is bedoeld voor auto's die Tibber niet zelf kan uitlezen.

De integratie gebruikt de interne API van de Tibber-app met je eigen Tibber-account. Ze staat los van de officiële Tibber-integratie van Home Assistant en is niet officieel. Tibber kan de API zonder aankondiging wijzigen.

## Wat kan het

- `set_vehicle_soc`: de SoC van een auto in Tibber instellen.
- `get_connected_vehicle`: de auto's van je home opvragen.
- `get_chargers_and_vehicles`: de laders van je home opvragen, met hun `charger_id`.
- `set_preferred_vehicle`: kiezen welke auto de lader gebruikt.

## Installatie

### Via de Marketplace (HACS)

1. Open de Marketplace in Home Assistant en voeg deze repository toe:
   `https://github.com/Elibart-home/tibber_soc_updater`
2. Installeer **Tibber SOC Updater**.
3. Herstart Home Assistant.

### Handmatig

1. Download de laatste release.
2. Kopieer de map `custom_components/tibber_soc_updater` naar de map `config/custom_components/` van Home Assistant.
3. Herstart Home Assistant.

## Instellen

1. Ga naar **Instellingen > Apparaten & diensten > Integratie toevoegen**.
2. Zoek **Tibber SOC Updater**.
3. Vul het e-mailadres en wachtwoord van je Tibber-account in.

## Je ID's opzoeken

Je hebt meestal geen ID's nodig. Heb je maar één home, één lader en één auto, dan vindt de integratie ze zelf. Heb je meer dan één auto, geef dan een `vehicle_name` of `vehicle_id` mee.

### Auto's en laders in Home Assistant

1. Ga naar **Ontwikkelaarstools > Acties**.
2. Voer `tibber_soc_updater.get_connected_vehicle` uit voor je auto's, of `tibber_soc_updater.get_chargers_and_vehicles` voor je laders.
3. Het antwoord bevat `home_id`, `vehicles` (met `id` en `name`) of `chargers` (met `id` en `name`).

Voorbeeld van een antwoord:

```yaml
home_id: 00000000-0000-0000-0000-000000000000
chargers:
  - id: 11111111-1111-1111-1111-111111111111
    name: GPN000000
```

### Via PowerShell

Als je liever een script gebruikt, draai dan `getIDs.ps1` uit deze repository. Vul bovenaan `$Email` en `$Password` in. Het script toont je `home_id`, je auto's en je laders (`charger_id`). Dit werkt voor elke lader die Tibber in de app toont.

Zet je wachtwoord nooit in een bestand dat je deelt of publiceert.

## Acties

### set_vehicle_soc

Stelt de SoC van een auto in.

| Veld | Verplicht | Uitleg |
|---|---|---|
| `battery_level` | ja | Percentage, 0 tot 100 |
| `vehicle_name` | nee | Naam van de auto zoals in de Tibber-app, mag een deel van de naam zijn |
| `vehicle_id` | nee | ID van de auto, heeft voorrang op de naam |
| `home_id` | nee | Nodig als je meerdere homes hebt |

Heb je één auto, dan kies je die automatisch. Heb je er meer, geef dan `vehicle_name` of `vehicle_id` op.

```yaml
action: tibber_soc_updater.set_vehicle_soc
data:
  battery_level: 80
  vehicle_name: "Chevrolet"
```

### get_connected_vehicle

Geeft de auto's van je home terug. Heb je meerdere homes, geef dan `home_id` op. De SoC en laadstatus zijn alleen gevuld voor auto's die Tibber zelf uitleest.

```yaml
action: tibber_soc_updater.get_connected_vehicle
data: {}
```

### get_chargers_and_vehicles

Geeft de laders van je home terug, met `id` en `name`.

```yaml
action: tibber_soc_updater.get_chargers_and_vehicles
data: {}
```

### set_preferred_vehicle

Kiest welke auto de lader gebruikt.

| Veld | Verplicht | Uitleg |
|---|---|---|
| `vehicle_name` of `vehicle_id` | ja, één van beide | De auto die de lader moet gebruiken |
| `charger_id` | nee | Nodig als je meerdere laders hebt |
| `home_id` | nee | Nodig als je meerdere homes hebt |

```yaml
action: tibber_soc_updater.set_preferred_vehicle
data:
  vehicle_name: "Chevrolet"
```

Tibber verwerkt de wissel pas na ongeveer 20 seconden.

## Voorbeeld: automatisering

```yaml
automation:
  - alias: "Tibber: SoC bijwerken"
    triggers:
      - trigger: state
        entity_id: sensor.mijn_auto_batterij
    actions:
      - action: tibber_soc_updater.set_vehicle_soc
        data:
          battery_level: "{{ states('sensor.mijn_auto_batterij') | int }}"
          vehicle_name: "Chevrolet"
```

## Beperkingen

- De integratie maakt geen sensoren of entiteiten aan. Ze biedt alleen acties.
- De SoC kun je alleen instellen voor handmatig toegevoegde auto's.
- Auto's die Tibber via de fabrikant uitleest, behoeven deze integratie niet.
- De interne API is niet gedocumenteerd en kan veranderen.

## Problemen oplossen

**De acties ontbreken.** Herstart Home Assistant volledig en kijk in **Instellingen > Systeem > Logboeken** naar meldingen van `tibber_soc_updater`.

**Inloggen mislukt.** Controleer je e-mail en wachtwoord in de Tibber-app. De integratie probeert het opnieuw als Tibber tijdelijk niet bereikbaar is.

**"Meerdere homes gevonden".** Geef `home_id` op. Die staat in het antwoord van `get_connected_vehicle`.

**"Kan voertuig niet automatisch bepalen".** Geef `vehicle_name` of `vehicle_id` op.

**"Voertuig wisselen mislukt".** Controleer de `charger_id` of laat hem weg als je één lader hebt. Vraag hem anders op met `get_chargers_and_vehicles`. Ook een ongeldige `vehicle_id` kan deze fout geven.

### Debuglogging

```yaml
logger:
  default: info
  logs:
    custom_components.tibber_soc_updater: debug
```

## Bijdragen

Meld bugs en verbeteringen via een issue op de [GitHub-repository](https://github.com/Elibart-home/tibber_soc_updater/issues) of dien een pull request in.

## Licentie

Apache License 2.0. Zie het bestand LICENSE.

## Disclaimer

Deze integratie is niet officieel en wordt niet ondersteund door Tibber. Gebruik op eigen risico.