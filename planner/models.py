from django.db import models


class Station(models.Model):
    """A US truck stop and its retail fuel price, loaded by `import_stations`."""

    opis_id = models.PositiveIntegerField(unique=True)
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=200)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2)
    price_per_gallon = models.DecimalField(max_digits=8, decimal_places=5)
    # The source data has no coordinates, so these are the centre of the station's town.
    latitude = models.FloatField()
    longitude = models.FloatField()

    class Meta:
        ordering = ("opis_id",)

    def __str__(self):
        return f"{self.name} ({self.city}, {self.state})"
