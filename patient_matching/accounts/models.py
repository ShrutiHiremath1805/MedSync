from django.db import models

class Hospital(models.Model):
    name = models.CharField(max_length=100)
    hospital_license = models.BinaryField()  # Store binary data for the license