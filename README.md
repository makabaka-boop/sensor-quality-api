# 多源传感器数据质量校验与异常解释服务

这是一个基于 Django REST Framework 的后端 API 服务，用于接入多类监测点的采样数据，执行传感指标质量校验，并沉淀异常解释、质量评分和历史快照。

项目重点不是通用后台 CRUD，而是围绕传感器数据可信度展开：

- 管理监测点、传感指标和质量阈值
- 接收数据采集员提交的采样记录
- 根据指标上下限和枚举状态识别异常采样值
- 记录校准、维护和质量异常处置过程
- 生成每日/每周数据质量简报
- 计算监测点质量评分并保留扣分原因
- 支持历史快照、趋势对比和异常时间线查询

## 技术栈

- Python
- Django
- Django REST Framework
- djangorestframework-simplejwt
- django-filter
- SQLite
- openpyxl
- reportlab

## 角色

- 平台配置员：配置监测点、传感指标、评分权重和风险阈值
- 数据采集员：提交采样、校准、维护记录并上报质量异常
- 质量分析员：查看历史快照、趋势、质量评分和导出简报

## 主要接口

- `/api/monitoring-points/`：监测点管理
- `/api/inspection-items/`：传感指标配置
- `/api/inspection-records/`：采样记录接入
- `/api/calibration-records/`：校准记录
- `/api/maintenance-records/`：维护记录
- `/api/incidents/`：质量异常记录与处置
- `/api/snapshots/`：历史快照、趋势和时间线
- `/api/reports/`：数据质量日报/周报导出
- `/api/health-scores/`：质量评分与异常解释

## 本地运行

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py init_test_data
python manage.py runserver
```
