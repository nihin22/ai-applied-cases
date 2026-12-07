# Data notes

The dataset covers **115 of the 140** listed companies in the database export. Reports come from the public Nasdaq Nordic news archive and company websites, and only reports published from June 2025 were accepted. Profit is P/L for the period (net income) from Orbis in thousands of DKK, for the last available year.

Each report was scored from 10 sample pages by `gemini-flash-lite-latest`, using the approved definition in `fancy_definition.txt`.

## Companies not included (25)

No usable annual-report PDF was found automatically. Several publish only an ESEF file (xhtml/zip) in the archive, and others had no matching announcement from June 2025 onwards.

- ISS A/S
- DAMPSKIBSSELSKABET NORDEN A/S
- BIOMAR GROUP A/S
- SPAREKASSEN SJALLAND-FYN A/S
- NORTH MEDIA A/S
- GABRIEL HOLDING A/S
- SKJERN BANK A/S
- BANKNORDIK P/F
- BANK OF GREENLAND
- KREDITBANKEN A/S
- ROBLON A/S
- LOLLANDS BANK A/S
- BRONDBY IF A/S
- ERRIA A/S
- OESTJYDSK BANK A/S
- PAPIRFABRIKKEN INVEST
- EGNSINVEST EJENDOMME TYSKLAND A/S
- BAR DJUS A/S
- DANISH AEROSPACE AND DEFENCE COMPANY A/S
- NORM INVEST FONDSMAEGLERSELSKAB A/S
- MDUNDO.COM AS
- FASTPASSCORP A/S
- 5TH PLANET GAMES A/S
- STRATEGIC EUROPAEISKE AKTIER A/S
- DECIDEACT A/S
