from django.db import migrations


DAYS = ("lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo")


def _schedule(hour):
    return {
        season: {day: hour for day in DAYS}
        for season in ("invierno", "verano")
    }


def forwards(apps, schema_editor):
    Sorteo = apps.get_model("sorteos", "Sorteo")
    old = Sorteo.objects.filter(nombre="Loteka 7:50 PM").first()
    new = Sorteo.objects.filter(nombre="Loteka 7:55 PM").first()

    if old and new and old.pk != new.pk:
        raise RuntimeError(
            "No se puede corregir Loteka: existen simultáneamente "
            "'Loteka 7:50 PM' y 'Loteka 7:55 PM'. Conciliar ambos registros "
            "antes de migrar para no separar el histórico."
        )

    draw = old or new
    if draw is None:
        return

    draw.nombre = "Loteka 7:55 PM"
    draw.horarios = _schedule("19:55")
    draw.save(update_fields=["nombre", "horarios"])


def backwards(apps, schema_editor):
    Sorteo = apps.get_model("sorteos", "Sorteo")
    old = Sorteo.objects.filter(nombre="Loteka 7:55 PM").first()
    new = Sorteo.objects.filter(nombre="Loteka 7:50 PM").first()

    if old and new and old.pk != new.pk:
        raise RuntimeError(
            "No se puede revertir Loteka: existen simultáneamente "
            "'Loteka 7:55 PM' y 'Loteka 7:50 PM'. Conciliar ambos registros "
            "antes de revertir."
        )

    draw = old or new
    if draw is None:
        return

    draw.nombre = "Loteka 7:50 PM"
    draw.horarios = _schedule("19:50")
    draw.save(update_fields=["nombre", "horarios"])


class Migration(migrations.Migration):
    dependencies = [("sorteos", "0005_correct_florida_draw_schedule")]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
