"""La configuration ne doit ni casser l'URL de la base, ni révéler le mot de passe."""

from sqlalchemy import make_url

from app.config import Settings


def test_mot_de_passe_avec_caracteres_speciaux():
    settings = Settings(_env_file=None, postgres_password="p@ss/w:rd%")
    url = settings.database_url.render_as_string(hide_password=False)
    assert make_url(url).password == "p@ss/w:rd%"
    assert make_url(url).host == settings.postgres_host


def test_mot_de_passe_masque_a_l_affichage():
    settings = Settings(_env_file=None, postgres_password="tres-secret")
    assert "tres-secret" not in repr(settings)
    assert "tres-secret" not in str(settings.database_url)
