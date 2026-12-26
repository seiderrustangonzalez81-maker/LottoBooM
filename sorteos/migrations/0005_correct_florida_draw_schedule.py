from django.db import migrations


DAYS = ("lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo")


def _schedule(hour):
    return {
        season: {day: hour for day in DAYS}
        for season in ("invierno", "verano")
    }


def forwards(apps, schema_editor):
    Sorteo = apps.get_model("sorteos", "Sorteo")
    changes = (
        ("Florida 1:35 PM", "Florida 1:30 PM", "13:30"),
        ("Florida 9:50 PM", "Florida 9:45 PM", "21:45"),
    )
    for old_name, new_name, hour in changes:
        draw = Sorteo.objects.filter(nombre=old_name).first()
        if draw is None:
            continue
        if Sorteo.objects.filter(nombre=new_name).exclude(pk=draw.pk).exists():
            raise RuntimeError(
                f"No se renombra {old_name}: ya existe {new_name}. "
                "Revisar los dos sorteos antes de migrar."
            )
        draw.nombre = new_name
        draw.horarios = _schedule(hour)
        draw.minutos_cierre = 5
        draw.save(update_fields=["nombre", "horarios", "minutos_cierre"])


def backwards(apps, schema_editor):
    Sorteo = apps.get_model("sorteos", "Sorteo")
    changes = (
        ("Florida 1:30 PM", "Florida 1:35 PM", "13:35"),
        ("Florida 9:45 PM", "Florida 9:50 PM", "21:50"),
    )
    for old_name, new_name, hour in changes:
        draw = Sorteo.objects.filter(nombre=old_name).first()
        if draw is None:
            continue
        if Sorteo.objects.filter(nombre=new_name).exclude(pk=draw.pk).exists():
            raise RuntimeError(
                f"No se revierte {old_name}: ya existe {new_name}. "
                "Revisar los dos sorteos antes de revertir."
            )
        draw.nombre = new_name
        draw.horarios = _schedule(hour)
        draw.minutos_cierre = 10
        draw.save(update_fields=["nombre", "horarios", "minutos_cierre"])


class Migration(migrations.Migration):
    dependencies = [("sorteos", "0004_sorteo_formas_juego")]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
