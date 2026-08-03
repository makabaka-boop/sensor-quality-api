from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0005_alter_dailysnapshot_options_and_more'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='dailysnapshot',
            name='unique_daily_snapshot_filter',
        ),
        migrations.RemoveConstraint(
            model_name='healthscorerecord',
            name='unique_daily_pen_score',
        ),
        migrations.RemoveIndex(
            model_name='dailysnapshot',
            name='api_dailysn_snapsho_2fcb91_idx',
        ),
        migrations.RemoveIndex(
            model_name='healthscorerecord',
            name='api_healths_score_d_a117b5_idx',
        ),
        migrations.RemoveIndex(
            model_name='incident',
            name='api_inciden_pen_id_201134_idx',
        ),
        migrations.RemoveIndex(
            model_name='inspectionrecord',
            name='api_inspect_pen_id_a3edcd_idx',
        ),
        migrations.RenameModel(
            old_name='Pen',
            new_name='MonitoringPoint',
        ),
        migrations.RenameModel(
            old_name='FeedingRecord',
            new_name='CalibrationRecord',
        ),
        migrations.RenameModel(
            old_name='CleaningRecord',
            new_name='MaintenanceRecord',
        ),
        migrations.RemoveIndex(
            model_name='calibrationrecord',
            name='api_feeding_pen_id_df5b56_idx',
        ),
        migrations.RemoveIndex(
            model_name='calibrationrecord',
            name='api_feeding_feeding_c9437b_idx',
        ),
        migrations.RemoveIndex(
            model_name='maintenancerecord',
            name='api_cleanin_pen_id_4a53fe_idx',
        ),
        migrations.RemoveIndex(
            model_name='maintenancerecord',
            name='api_cleanin_cleanin_f8ab0e_idx',
        ),
        migrations.RenameField(
            model_name='monitoringpoint',
            old_name='livestock_type',
            new_name='data_domain',
        ),
        migrations.RenameField(
            model_name='dailysnapshot',
            old_name='pen_filter_key',
            new_name='monitoring_point_filter_key',
        ),
        migrations.RenameField(
            model_name='inspectionrecord',
            old_name='pen',
            new_name='monitoring_point',
        ),
        migrations.RenameField(
            model_name='incident',
            old_name='pen',
            new_name='monitoring_point',
        ),
        migrations.RenameField(
            model_name='healthscorerecord',
            old_name='pen',
            new_name='monitoring_point',
        ),
        migrations.RenameField(
            model_name='calibrationrecord',
            old_name='pen',
            new_name='monitoring_point',
        ),
        migrations.RenameField(
            model_name='calibrationrecord',
            old_name='feeder',
            new_name='calibrator',
        ),
        migrations.RenameField(
            model_name='calibrationrecord',
            old_name='feed_type',
            new_name='calibration_medium',
        ),
        migrations.RenameField(
            model_name='calibrationrecord',
            old_name='feed_amount',
            new_name='calibration_amount',
        ),
        migrations.RenameField(
            model_name='calibrationrecord',
            old_name='feeding_time',
            new_name='calibration_time',
        ),
        migrations.RenameField(
            model_name='maintenancerecord',
            old_name='pen',
            new_name='monitoring_point',
        ),
        migrations.RenameField(
            model_name='maintenancerecord',
            old_name='cleaner',
            new_name='maintainer',
        ),
        migrations.RenameField(
            model_name='maintenancerecord',
            old_name='cleaning_type',
            new_name='maintenance_type',
        ),
        migrations.RenameField(
            model_name='maintenancerecord',
            old_name='cleaning_time',
            new_name='maintenance_time',
        ),
        migrations.RenameField(
            model_name='maintenancerecord',
            old_name='disinfectant_used',
            new_name='reagent_used',
        ),
        migrations.RenameField(
            model_name='healthscorerecord',
            old_name='feeding_completion_score',
            new_name='calibration_completion_score',
        ),
        migrations.RenameField(
            model_name='healthscorerecord',
            old_name='cleaning_completion_score',
            new_name='maintenance_completion_score',
        ),
        migrations.RenameField(
            model_name='healthscorerecord',
            old_name='feeding_completion_rate',
            new_name='calibration_completion_rate',
        ),
        migrations.RenameField(
            model_name='healthscorerecord',
            old_name='cleaning_completion_rate',
            new_name='maintenance_completion_rate',
        ),
        migrations.AlterField(
            model_name='calibrationrecord',
            name='calibration_medium',
            field=models.CharField(max_length=100, verbose_name='校准介质类型'),
        ),
        migrations.AlterField(
            model_name='calibrationrecord',
            name='calibration_amount',
            field=models.FloatField(verbose_name='校准用量'),
        ),
        migrations.AlterField(
            model_name='calibrationrecord',
            name='calibration_time',
            field=models.DateTimeField(default=django.utils.timezone.now, verbose_name='校准时间'),
        ),
        migrations.AlterField(
            model_name='calibrationrecord',
            name='calibrator',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='calibration_records', to=settings.AUTH_USER_MODEL, verbose_name='校准人'),
        ),
        migrations.AlterField(
            model_name='calibrationrecord',
            name='monitoring_point',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='calibration_records', to='api.monitoringpoint', verbose_name='监测点'),
        ),
        migrations.AlterField(
            model_name='maintenancerecord',
            name='maintainer',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='maintenance_records', to=settings.AUTH_USER_MODEL, verbose_name='维护人'),
        ),
        migrations.AlterField(
            model_name='maintenancerecord',
            name='maintenance_type',
            field=models.CharField(choices=[('DAILY', '日常维护'), ('DISINFECTION', '复位'), ('DEEP_CLEAN', '深度维护'), ('WASTE_REMOVAL', '缓存清理')], default='DAILY', max_length=30, verbose_name='维护类型'),
        ),
        migrations.AlterField(
            model_name='maintenancerecord',
            name='maintenance_time',
            field=models.DateTimeField(default=django.utils.timezone.now, verbose_name='维护时间'),
        ),
        migrations.AlterField(
            model_name='maintenancerecord',
            name='monitoring_point',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='maintenance_records', to='api.monitoringpoint', verbose_name='监测点'),
        ),
        migrations.AlterField(
            model_name='healthscoreconfig',
            name='dimension_key',
            field=models.CharField(choices=[('inspection_abnormal', '采样异常数量'), ('open_incidents', '未处理质量异常'), ('calibration_completion', '校准完成情况'), ('maintenance_completion', '维护完成情况'), ('capacity_ratio', '负载容量占比')], max_length=50, unique=True, verbose_name='评分维度'),
        ),
        migrations.AlterField(
            model_name='healthscoredetail',
            name='source_type',
            field=models.CharField(choices=[('inspection_abnormal', '采样异常'), ('open_incident', '未处理质量异常'), ('incident_resolved', '质量异常解决'), ('calibration_incomplete', '校准未完成'), ('maintenance_incomplete', '维护未完成'), ('capacity_abnormal', '负载容量异常'), ('manual_adjust', '人工调整')], max_length=30, verbose_name='来源类型'),
        ),
    ]
