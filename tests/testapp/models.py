"""
Models used by the test suite.

They deliberately declare every shape flexport has to cope with in production:
concrete fields of many types, forward and reverse relations, a self referencing
foreign key, a many to many, properties returning a scalar, a dict or a list of
dicts, the ``<name>_keys`` multi column convention, ``get_FOO_display`` and a
plain method.
"""

from django.conf import settings
from django.db import models


class Zona(models.Model):
    descrizione = models.CharField("Description", max_length=50)

    def __str__(self):
        return self.descrizione


class Cantina(models.Model):
    nome = models.CharField("Name", max_length=50)
    zona = models.ForeignKey(Zona, verbose_name="Area", on_delete=models.CASCADE)

    def __str__(self):
        return self.nome


class Fornitore(models.Model):
    ragione_sociale = models.CharField("Company name", max_length=80)
    cantina = models.ForeignKey(Cantina, verbose_name="Winery", null=True, blank=True, on_delete=models.CASCADE)

    def __str__(self):
        return self.ragione_sociale


class Varieta(models.Model):
    # deliberately accented, to exercise the accent insensitive search
    descrizione = models.CharField("Descrizione varietà", max_length=50)

    def __str__(self):
        return self.descrizione


class SchedaTecnica(models.Model):
    note = models.TextField("Notes", blank=True, default="")

    def __str__(self):
        return self.note


class Appezzamento(models.Model):
    TIPI = (("A", "High"), ("B", "Low"))

    codice = models.CharField("Code", max_length=20)
    tipo = models.CharField("Kind", max_length=1, choices=TIPI, default="A")
    superficie = models.DecimalField("Surface", max_digits=8, decimal_places=2, default=0)
    data_impianto = models.DateField("Planting date", null=True, blank=True)
    attivo = models.BooleanField("Active", default=True)
    allegato = models.FileField("Attachment", upload_to="allegati/", blank=True)

    fornitore = models.ForeignKey(
        Fornitore,
        verbose_name="Supplier",
        null=True,
        blank=True,
        related_name="appezzamenti",
        on_delete=models.CASCADE,
    )
    prev_year = models.ForeignKey(
        "self",
        verbose_name="Previous year",
        null=True,
        blank=True,
        related_name="next_years",
        on_delete=models.SET_NULL,
    )
    varieta = models.ManyToManyField(Varieta, verbose_name="Varieties", blank=True)
    scheda = models.OneToOneField(
        SchedaTecnica,
        verbose_name="Technical sheet",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    class Meta:
        verbose_name = "Plot"

    def __str__(self):
        return self.codice

    # plain scalar property
    @property
    def etichetta(self):
        return "%s/%s" % (self.codice, self.tipo)

    # dict property with an explicit header list: expands to two columns
    geo_xy_keys = ["x", "y"]

    @property
    def geo_xy(self):
        return {"x": 11.5, "y": 46.5}

    # dict property without header list: keys drive the columns
    @property
    def misure(self):
        return {"alt": 250, "pend": 12}

    # list of dicts with an explicit header list: expands columns and duplicates rows
    trattamenti_keys = ["data", "prodotto"]
    # one style per generated column, named after a StyleExport
    trattamenti_styles = {"data": "Date cells", "prodotto": "Text cells"}

    @property
    def trattamenti(self):
        return [
            {"data": "2025-05-12", "prodotto": "Zolfo"},
            {"data": "2025-06-02", "prodotto": "Rame"},
        ]

    # list of scalars: duplicates rows on a single column
    @property
    def note_multiple(self):
        return ["prima", "seconda"]

    # empty list: must not blow up
    @property
    def vuoto(self):
        return []

    # plain method, not a property: today it is not offered as a field
    def metodo_semplice(self):
        return "chiamato"


class Trattamento(models.Model):
    appezzamento = models.ForeignKey(
        Appezzamento, verbose_name="Plot", related_name="trattamenti_rel", on_delete=models.CASCADE
    )
    data = models.DateField("Date")
    prodotto = models.CharField("Product", max_length=40)
    # same verbose name as SchedaTecnica.note on purpose: two paths, one header
    note = models.CharField("Notes", max_length=80, blank=True, default="")

    def __str__(self):
        return self.prodotto


# The geographic exports need a geometry column. The model is unmanaged and is
# only ever fed unsaved instances, so no spatial database is required.
if getattr(settings, "HAS_GIS", False):
    from django.contrib.gis.db import models as gis_models

    class Rilievo(models.Model):
        codice = models.CharField("Code", max_length=20)
        note = models.CharField("Notes", max_length=80, blank=True, default="")
        geo = gis_models.PointField("Position", srid=4326, null=True, blank=True)

        class Meta:
            verbose_name = "Survey"
            managed = False

        def __str__(self):
            return self.codice
