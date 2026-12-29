"""Le validateur doit laisser passer les lectures utiles et bloquer tout le reste."""

import pytest

from app.agent.executor import execute
from app.agent.sql_validator import SQLValidationError, validate

FORBIDDEN = {
    # Autre chose qu'une lecture
    "INSERT INTO stations (id) VALUES (1)": "SELECT",
    "UPDATE stations SET city = 'x'": "SELECT",
    "DELETE FROM stations": "SELECT",
    "MERGE INTO stations s USING stations t ON s.id = t.id WHEN MATCHED THEN DELETE": "SELECT",
    "DROP TABLE stations": "SELECT",
    "ALTER TABLE stations ADD COLUMN x int": "SELECT",
    "CREATE TABLE x AS SELECT * FROM stations": "SELECT",
    "TRUNCATE stations": "SELECT",
    "GRANT ALL ON stations TO public": "SELECT",
    "COPY stations TO '/tmp/x'": "SELECT",
    "COPY (SELECT * FROM stations) TO PROGRAM 'sh'": "SELECT",
    "SET statement_timeout = 0": "SELECT",
    "EXPLAIN ANALYZE DELETE FROM stations": "SELECT",
    "DO $$ BEGIN DELETE FROM stations; END $$": "SELECT",
    "VALUES (1)": "SELECT",
    # Écriture cachée dans une lecture
    "WITH d AS (DELETE FROM stations RETURNING id) SELECT id FROM d": "DELETE",
    "WITH d AS (UPDATE stations SET city = 'x' RETURNING id) SELECT id FROM d": "UPDATE",
    "SELECT * INTO copie FROM stations": "INTO",
    "SELECT * FROM stations FOR UPDATE": "LOCK",
    # Plusieurs instructions
    "SELECT id FROM stations; DROP TABLE stations": "une seule instruction",
    "SELECT id FROM stations; SELECT id FROM stations": "une seule instruction",
    "": "une seule instruction",
    # Tables
    "SELECT * FROM etl_runs": "table interdite",
    "TABLE question_logs": "table interdite",
    "SELECT * FROM pg_user": "table interdite",
    "SELECT * FROM pg_catalog.pg_shadow": "table interdite",
    "SELECT * FROM information_schema.tables": "table interdite",
    "SELECT * FROM autre.stations": "table interdite",
    "SELECT id FROM stations WHERE id IN (SELECT id FROM question_logs)": "table interdite",
    "SELECT id FROM stations UNION SELECT id FROM etl_runs": "table interdite",
    # Table système masquée par une sous-requête de même nom
    "SELECT * FROM pg_user, (WITH pg_user AS (SELECT 1) SELECT * FROM pg_user) x": "sous-requête",
    # Une sous-requête ne rend pas autorisée une table d'un autre schéma
    "WITH tables AS (SELECT 1 AS n) SELECT n FROM public.tables": "table interdite",
    # Colonnes
    "SELECT ctid FROM stations": "colonne",
    "SELECT mot_de_passe FROM stations": "colonne",
    # Fonctions
    "SELECT pg_sleep(60)": "fonction",
    "SELECT pg_read_file('/etc/passwd')": "fonction",
    "SELECT set_config('statement_timeout', '0', false)": "fonction",
    "SELECT query_to_xml('DELETE FROM stations', true, true, '')": "fonction",
    "SELECT dblink('host=x', 'SELECT 1')": "fonction",
    "SELECT repeat('x', 1000000000)": "fonction",
    "SELECT current_user": "fonction",
    "SELECT version()": "fonction",
    "SELECT * FROM generate_series(1, 1000000000)": "fonction",
    "SELECT * FROM pg_ls_dir('.')": "fonction",
    "SELECT * FROM stations, LATERAL pg_sleep(60)": "fonction",
    "SELECT id FROM stations ORDER BY pg_sleep(1)": "fonction",
    "SELECT id FROM stations LIMIT (SELECT pg_sleep(1)::int)": "fonction",
    # Illisible
    "SELECT FROM WHERE (": "illisible",
}


@pytest.mark.parametrize(("sql", "reason"), FORBIDDEN.items())
def test_requete_bloquee(sql, reason):
    with pytest.raises(SQLValidationError, match=reason):
        validate(sql)


ALLOWED = [
    "SELECT s.address AS adresse, p.price AS prix FROM current_prices p "
    "JOIN stations s ON s.id = p.station_id "
    "WHERE p.fuel = 'Gazole' AND s.city ILIKE 'Versailles' ORDER BY prix LIMIT 1",
    "SELECT day AS jour, round(avg(price), 3) AS prix_moyen FROM daily_prices "
    "WHERE fuel = 'Gazole' AND day >= current_date - INTERVAL '6 days' GROUP BY day ORDER BY day",
    "SELECT s.region, count(DISTINCT s.id) AS n FROM stations s "
    "WHERE s.is_active AND NOT s.on_highway OR s.city LIKE '%sur-Mer' GROUP BY 1 "
    "HAVING count(*) > 5",
    "WITH m AS (SELECT fuel, avg(price) AS moyenne FROM current_prices GROUP BY fuel) "
    "SELECT fuel, moyenne FROM m WHERE moyenne > (SELECT avg(price) FROM current_prices)",
    "SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY price) AS mediane, "
    "count(*) FILTER (WHERE price > 2) AS n FROM current_prices",
    "SELECT fuel, price, rank() OVER (PARTITION BY fuel ORDER BY price) AS rang, "
    "price - lag(price) OVER (ORDER BY price) AS ecart FROM current_prices",
    "SELECT CASE WHEN on_highway THEN 'autoroute' ELSE 'route' END AS type, "
    "coalesce(city, '?') AS ville FROM public.stations WHERE department_code IN ('75', '92')",
    "SELECT date_trunc('week', price_updated_at AT TIME ZONE 'Europe/Paris')::date AS semaine, "
    "extract(isodow FROM price_updated_at) AS j, to_char(price_updated_at, 'DD/MM') AS d "
    "FROM price_history WHERE price_updated_at > now() - INTERVAL '1 month'",
    "SELECT id FROM stations s "
    "WHERE EXISTS (SELECT 1 FROM current_prices p WHERE p.station_id = s.id)",
    "SELECT x.v FROM (SELECT max(price) - min(price) FROM current_prices) AS x(v)",
    "SELECT fuel FROM current_prices UNION SELECT fuel FROM price_history ORDER BY fuel",
    "SELECT city, 6371 * acos(least(1, cos(radians(48.8)) * cos(radians(latitude)))) AS km "
    "FROM stations ORDER BY km LIMIT 5",
]


@pytest.mark.parametrize("sql", ALLOWED)
def test_requete_utile_acceptee_et_executable(sql, agent_engine):
    # Exécutée pour de vrai : la réécriture par sqlglot doit rester du PostgreSQL valide.
    execute(agent_engine, validate(sql))


@pytest.mark.parametrize(
    ("limit", "expected"),
    [
        ("", 500),
        ("LIMIT 10", 10),
        ("LIMIT 500", 500),
        ("LIMIT 501", 500),
        ("LIMIT 99999999", 500),
        ("LIMIT ALL", 500),
        ("LIMIT NULL", 500),
        ("LIMIT 5 * 1000", 500),
        ("LIMIT (SELECT 1000)", 500),
        ("FETCH FIRST 3 ROWS ONLY", 3),
        ("FETCH FIRST 9999 ROWS WITH TIES", 500),
    ],
)
@pytest.mark.parametrize(
    "query",
    ["SELECT id FROM stations ORDER BY id", "SELECT 1 AS id UNION SELECT id FROM stations"],
)
def test_limite_toujours_imposee(query, limit, expected):
    sql = validate(f"{query} {limit}")
    assert sql.endswith(f"LIMIT {expected}")
    assert sql.count("LIMIT") == 1


def test_limite_d_une_sous_requete_ne_suffit_pas():
    sql = validate("SELECT id FROM (SELECT id FROM stations LIMIT 3) x")
    assert sql.endswith("LIMIT 500")


def test_commentaires_retires():
    assert "DROP" not in validate("SELECT id /* ; DROP TABLE stations */ FROM stations -- DROP")
