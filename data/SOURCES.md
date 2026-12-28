# Sources des données

## Prix des carburants en France – Flux instantané v2

- **Producteur** : DGCCRF (Direction générale de la concurrence, de la consommation et de la répression des fraudes)
- **Page officielle** : <https://data.economie.gouv.fr/explore/dataset/prix-des-carburants-en-france-flux-instantane-v2>
- **Licence** : [Licence Ouverte v2.0 (Etalab)](https://www.etalab.gouv.fr/wp-content/uploads/2017/04/ETALAB-Licence-Ouverte-v2.0.pdf), qui autorise la réutilisation en citant la source et la date de mise à jour
- **Vérifié le** : 28 décembre 2026
- **Date des données** : enregistrée à chaque import dans la table `etl_runs`

### Modifications apportées

- une ligne par station et par carburant, au lieu d'une ligne par station ;
- dates converties de l'heure de Paris vers UTC : le flux les annonce en UTC, mais donne l'heure de Paris ;
- espaces superflus retirés des textes ;
- prix, dates et stations invalides écartés, coordonnées hors de France vidées. Le nombre de cas est dans le rapport de chaque import.

Les horaires, services et ruptures de stock ne sont pas importés.
