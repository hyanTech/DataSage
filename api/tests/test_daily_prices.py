"""Vue daily_prices : prix en vigueur à la fin de chaque jour."""

from sqlalchemy import text

from tests.test_import import query


def test_prix_reconstitue_jour_par_jour(engine):
    with engine.begin() as conn:
        conn.execute(
            text("""
            INSERT INTO stations (id, postal_code, on_highway, is_active)
            VALUES (1, '78000', false, true), (2, '78000', false, false);
            -- Premier import il y a 4 jours
            INSERT INTO etl_runs (source, status, started_at, finished_at)
            VALUES ('x', 'success', now() - interval '4 days', now());
            INSERT INTO price_history (station_id, fuel, price_updated_at, price)
            SELECT s, 'Gazole', (current_date - d) + h * interval '1 hour', p
            FROM (VALUES
                (1, 30, 10, 1.5),  -- avant le premier import, encore en vigueur ensuite
                (1, 2, 9, 1.6),    -- deux changements le même jour : le dernier compte
                (1, 2, 11, 1.7),
                (2, 3, 10, 1.9)    -- station disparue depuis
            ) AS v (s, d, h, p);
            INSERT INTO current_prices VALUES (1, 'Gazole', 1.7, now());
            """)
        )
    sql = """SELECT station_id, current_date - day, price::float FROM daily_prices
             ORDER BY station_id, day"""
    assert query(engine, sql) == [
        (1, 4, 1.5),
        (1, 3, 1.5),
        (1, 2, 1.7),
        (1, 1, 1.7),
        (1, 0, 1.7),
        (2, 3, 1.9),
    ]
