# Gebruikerstest beheer – script en resultaten

Doel: nagaan of een redacteur zonder technische kennis de zes meest voorkomende taken alleen kan uitvoeren in het
beheer (`/beheer/`). Afspraak uit PLAN-2.md (M6): de eigenaar zit naast de redacteur, kijkt mee en helpt **niet**. De
handleiding in het beheer (*Handleiding* in het menu) hoort bij het product en mag gebruikt worden.

Schrijf in dit document geen namen, e-mailadressen, telefoonnummers of wachtwoorden van echte personen. Noem de
testpersoon "de redacteur".

## 1. Voorbereiding (eigenaar, vóór de test)

1. Start de lokale omgeving (zie `README.md`, "Run locally") en zet de inhoud terug naar de beginsituatie. Dit wist
   alle lokale gegevens, ook accounts en berichten:

   ```powershell
   docker compose --env-file .env.local -f docker-compose.local.yml up -d --build
   docker exec -it fuji-yama-local-cms python manage.py seed_content --confirm-reset=fujiyama
   ```

2. Meld je aan als beheerder op `http://localhost:8080/beheer/` en maak een account voor de redacteur:
   *Instellingen → Gebruikers → Voeg een gebruiker toe*, tabblad *Rollen*: vink **Redacteur** aan. Kies een tijdelijk
   wachtwoord; de redacteur kiest bij de eerste aanmelding een eigen wachtwoord. Tweestapsverificatie is voor
   redacteuren niet verplicht.
3. Stuur één testbericht via het contactformulier op `http://localhost:8080/contact/`, met verzonnen gegevens:
   naam **Testpersoon**, e-mail **test@example.com**, bericht **Dit is een testbericht voor de gebruikerstest.**
4. Leg een foto klaar op de computer (een willekeurige foto, liefst een portret) voor taak 4.
5. Meld je af. Laat de redacteur zich zelf aanmelden en het eigen wachtwoord kiezen; dat telt niet als taak.

Liggen de datums hieronder al in het verleden, neem dan dezelfde weekdag een jaar later.

## 2. De taken (voor te lezen aan de redacteur)

Lees elke taak voor of geef ze op papier. Zeg niet waar iets staat in het menu. Start de tijd zodra de taak gelezen
is en stop zodra de redacteur zegt dat ze klaar is.

1. **Periode zonder training.** "Tijdens de paasvakantie, van maandag 29/03/2027 tot en met zondag 11/04/2027, is er
   voor niemand training. Zet dat op de website."
2. **Activiteit.** "Op zondag 25/04/2027 is er een clubkampioenschap, van 14:00 tot 17:00, in onze eigen sporthal. Zet
   het in de kalender, met een korte uitleg."
3. **Training verplaatsen.** "De training van de senioren op vrijdag 12/03/2027 begint uitzonderlijk om 19:00 en
   eindigt om 20:30. Pas dat aan."
4. **Foto van een trainer.** "Vervang de foto van Lize Van Kerkhove op de pagina Over ons door de foto die klaarstaat."
5. **Bericht beantwoord.** "Er is een bericht binnengekomen via het contactformulier. Stel dat je het beantwoord hebt:
   duid het aan als beantwoord." (Er hoeft geen e-mail verstuurd te worden.)
6. **Telefoonnummer.** "Het telefoonnummer van Céline De Munck wordt 0470 12 34 56. Pas het aan."

## 3. Wanneer is een taak geslaagd?

Een taak is geslaagd als **alle drie** kloppen:

- het resultaat is juist (zie de controle hieronder);
- de redacteur kwam er zonder hulp van de eigenaar (de handleiding gebruiken mag);
- het lukte binnen 5 minuten.

Controle door de eigenaar na elke taak (in een ander venster, niet aangemeld of als beheerder):

| Taak | Waar controleren | Juist als |
| --- | --- | --- |
| 1 | `/training/` en `/kalender/2027/04/` | De paasvakantie staat erin voor alle groepen, 29/03/2027–11/04/2027; geen trainingen in die periode. |
| 2 | `/kalender/2027/04/` | Clubkampioenschap op zondag 25/04/2027, 14:00–17:00, in de eigen sporthal, met uitleg. |
| 3 | `/kalender/2027/03/` | Senioren op vrijdag 12/03/2027 van 19:00 tot 20:30; de andere vrijdagen blijven 20:00–21:30. |
| 4 | `/over-ons/` | Lize Van Kerkhove heeft de nieuwe foto; de andere trainers zijn ongewijzigd. |
| 5 | Beheer → *Berichten* | Het testbericht heeft de status beantwoord. |
| 6 | `/contact/` en de voettekst | Céline De Munck: 0470 12 34 56; het andere nummer is ongewijzigd. |

## 4. Resultaten (in te vullen door de eigenaar)

Datum van de test: ____/____/________

| Taak | Geslaagd (ja/nee) | Tijd (min) | Hulp nodig? | Waar liep het stroef? Wat zei of deed de redacteur? |
| --- | --- | --- | --- | --- |
| 1. Periode zonder training | | | | |
| 2. Activiteit | | | | |
| 3. Training verplaatsen | | | | |
| 4. Foto van een trainer | | | | |
| 5. Bericht beantwoord | | | | |
| 6. Telefoonnummer | | | | |

Algemene opmerkingen (woorden die niet duidelijk waren, knoppen die niet gevonden werden, de handleiding):

-
-
-

## 5. Na de test

1. Geef het ingevulde formulier aan de ontwikkelaar (agent). Die lost de gevonden problemen op en past de handleiding
   aan.
2. De eigenaar controleert de oplossingen. Een nieuwe test met de redacteur is alleen nodig als de eigenaar dat vraagt.
3. Pas daarna is M6 aanvaard.
4. De testgegevens blijven alleen lokaal. Verwijder het account van de redacteur of zet de inhoud terug met
   `seed_content` (zie stap 1) als je de lokale omgeving opnieuw wilt gebruiken.
