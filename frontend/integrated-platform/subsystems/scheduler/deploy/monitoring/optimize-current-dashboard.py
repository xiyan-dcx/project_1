#!/usr/bin/env python3
"""Restructure the existing StarsL dashboard while preserving its UID and details."""
import copy
import json
import sys
from pathlib import Path

original = json.loads(Path(sys.argv[1]).read_text())
d = copy.deepcopy(original.get('dashboard', original))
ds = {'type': 'prometheus', 'uid': 'P1809F7CD0C75ACF3'}
old = {p['id']: copy.deepcopy(p) for p in d['panels']}
selected = 'node=~"${Node:regex}"'
instance = 'instance=~"${Node:regex}"'
namespace = 'namespace=~"${NameSpace:regex}"'
info = 'kube_pod_info{' + selected + ',' + namespace + '}'


def target(expr, ref='A', table=False):
    return {'refId': ref, 'expr': expr, 'datasource': ds,
            'format': 'table' if table else 'time_series',
            'instant': table, 'range': not table, 'legendFormat': '{{node}}'}


def stat(id, title, expr, x, warning=False, description=''):
    steps = [{'color': 'green', 'value': None}]
    if warning:
        steps.append({'color': 'red', 'value': 1})
    p = {'id': id, 'type': 'stat', 'title': title, 'description': description,
         'datasource': ds, 'gridPos': {'x': x, 'y': 1, 'w': 4, 'h': 4},
         'targets': [target(expr, table=True)],
         'fieldConfig': {'defaults': {'unit': 'none', 'decimals': 0,
             'noValue': '未采集', 'color': {'mode': 'thresholds'},
             'thresholds': {'mode': 'absolute', 'steps': steps}}, 'overrides': []},
         'options': {'colorMode': 'value', 'graphMode': 'none', 'textMode': 'value',
                     'reduceOptions': {'calcs': ['lastNotNull'], 'values': False}}}
    return p


def graph(id, title, expr, x, y, unit, description=''):
    return {'id': id, 'type': 'timeseries', 'title': title, 'description': description,
            'datasource': ds, 'gridPos': {'x': x, 'y': y, 'w': 12, 'h': 8},
            'targets': [target(expr)],
            'fieldConfig': {'defaults': {'unit': unit, 'min': 0, 'decimals': 1,
                'color': {'mode': 'palette-classic'},
                'custom': {'lineWidth': 2, 'fillOpacity': 5, 'spanNulls': False,
                           'axisLabel': '', 'axisCenteredZero': False}}, 'overrides': []},
            'options': {'tooltip': {'mode': 'multi', 'sort': 'desc'},
                        'legend': {'displayMode': 'list', 'placement': 'bottom', 'calcs': []}}}


def row(id, title, y, children=None):
    return {'id': id, 'type': 'row', 'title': title,
            'collapsed': children is not None, 'panels': children or [],
            'gridPos': {'x': 0, 'y': y, 'w': 24, 'h': 1}}


def group(ids, y, columns=2, height=8):
    result = []
    for i, id in enumerate(ids):
        p = old[id]
        p['gridPos'] = {'x': (i % columns) * (24 // columns),
                        'y': y + 1 + (i // columns) * height,
                        'w': 24 // columns, 'h': height}
        result.append(p)
    return result


def named(expr):
    return 'max by (node) (label_replace(' + expr + ', "node", "$1", "instance", "(.*)"))'


cpu = named('100 * (1 - avg by (instance) (rate(node_cpu_seconds_total{job="node-exporter",mode="idle",' + instance + '}[2m])))')
memory = named('100 * (1 - node_memory_MemAvailable_bytes{job="node-exporter",' + instance + '} / node_memory_MemTotal_bytes{job="node-exporter",' + instance + '})')
disk_filter = 'job="node-exporter",mountpoint="/",fstype!~"tmpfs|overlay|squashfs",' + instance
disk = named('100 * (1 - node_filesystem_avail_bytes{' + disk_filter + '} / node_filesystem_size_bytes{' + disk_filter + '})')
disk_free = named('node_filesystem_avail_bytes{' + disk_filter + '}')
ready = 'max by (node) (kube_node_status_condition{condition="Ready",status="true",' + selected + '})'
pressure = 'max by (node) (kube_node_status_condition{condition="DiskPressure",status="true",' + selected + '})'
coverage = named('up{job="node-exporter",' + instance + '}') + ' or on(node) (0 * max by(node)(kube_node_info{' + selected + '}))'
running = 'sum by (node) (' + info + ' and on(namespace,pod) (kube_pod_status_phase{phase="Running"} == 1))'


def phase_count(phase):
    return 'count(' + info + ' and on(namespace,pod) (kube_pod_status_phase{phase="' + phase + '"} == 1)) or vector(0)'


panels = [row(54, '集群运行概况', 0),
    stat(100, '就绪节点', 'sum(' + ready + ')', 0),
    stat(101, '运行中 Pod', phase_count('Running'), 4),
    stat(102, '等待中 Pod', phase_count('Pending'), 8, True),
    stat(103, '失败 Pod（未清理）', phase_count('Failed'), 12, True,
         '仍保存在 Kubernetes 中的失败对象，包含历史记录；不代表同时运行的任务数量。'),
    stat(104, '磁盘压力节点', 'sum(' + pressure + ')', 16, True),
    stat(105, '主机指标缺失节点', 'sum(1 - (' + coverage + '))', 20, True,
         '采集缺失不等于资源用量为零。缺失节点的 CPU、内存和磁盘显示“未采集”。')]
for p in panels:
    if p.get('id') in [102, 103, 105]:
        p['fieldConfig']['defaults']['thresholds']['steps'][-1]['color'] = 'orange'

columns = ['就绪状态', '磁盘状态', 'CPU 使用率', '内存使用率', '根盘使用率', '运行中 Pod', '主机采集']
# Preserve resource columns even when the selected node has no exporter.
# NaN is rendered as missing data, rather than inventing a zero reading.
missing = ' or on(node) ((0/0) * max by(node)(kube_node_info{' + selected + '}))'
table_expr = ' or '.join('label_replace((' + expr + '), "metric", "' + label + '", "node", ".*")'
    for label, expr in zip(columns, [ready, pressure, cpu + missing, memory + missing, disk + missing, running, coverage]))
table = {'id': 52, 'title': '节点健康与资源使用（整机）', 'type': 'table', 'datasource': ds,
         'description': 'CPU 与内存为整机实际使用量，包含系统进程；运行中 Pod 受命名空间筛选影响。Ready 与磁盘压力分别展示。',
         'gridPos': {'x': 0, 'y': 5, 'w': 24, 'h': 11},
         'targets': [target(table_expr, table=True)],
         'options': {'showHeader': True, 'cellHeight': 'md', 'sortBy': [{'displayName': '节点', 'desc': False}], 'footer': {'show': False}},
         'fieldConfig': {'defaults': {'unit': 'short', 'noValue': '未采集', 'decimals': 1,
                         'custom': {'align': 'center', 'filterable': True}}, 'overrides': []},
         'transformations': [{'id': 'labelsToFields', 'options': {'mode': 'columns', 'valueLabel': 'metric'}},
             {'id': 'merge', 'options': {}},
             {'id': 'organize', 'options': {'excludeByName': {'Time': True, 'metric': True},
                 'indexByName': {'node': 0, **{label: i+1 for i, label in enumerate(columns)}},
                 'renameByName': {'node': '节点'}}}]}
# Keep Prometheus labels on each instant series until labelsToFields pivots
# them. The datasource's table format flattens those labels too early.
table['targets'][0]['format'] = 'time_series'


def override(field, **values):
    table['fieldConfig']['overrides'].append({'matcher': {'id': 'byName', 'options': field},
        'properties': [{'id': key, 'value': value} for key, value in values.items()]})


for name in ['CPU 使用率', '内存使用率', '根盘使用率']:
    override(name, unit='percent', min=0, max=100,
             mappings=[{'type': 'special', 'options': {'match': 'null+nan', 'result': {'text': '未采集', 'color': 'gray'}}}],
             thresholds={'mode': 'absolute', 'steps': [{'value': None, 'color': 'green'}, {'value': 80, 'color': 'orange'}, {'value': 95, 'color': 'red'}]},
             **{'custom.cellOptions': {'type': 'color-text'}})
for name, good, bad, reversed in [('就绪状态', '就绪', '未就绪', False),
                                  ('磁盘状态', '正常', '磁盘压力', True),
                                  ('主机采集', '在线', '缺失', False)]:
    override(name, mappings=[{'type': 'value', 'options': {
        '1': {'text': bad if reversed else good, 'color': 'red' if reversed else 'green'},
        '0': {'text': good if reversed else bad, 'color': 'green' if reversed else 'red'}}}],
        **{'custom.cellOptions': {'type': 'color-text'}})
override('运行中 Pod', decimals=0)
override('节点', **{'custom.align': 'left', 'custom.width': 160})
panels += [table,
    graph(75, '各节点 CPU 实际使用率', cpu, 0, 15, 'percent', '整机 CPU，两分钟平均。缺失采集的节点不显示为零。'),
    graph(76, '各节点内存实际使用率', memory, 12, 15, 'percent', '整机内存，含系统进程。与容器内存申请量不是同一口径。'),
    graph(73, '各节点根盘可用空间', disk_free, 0, 23, 'bytes')]
network = old[78]
network['title'] = 'Pod 网络吞吐（按节点）'
network['description'] = 'Pod 网络流量汇总，表示工作负载流量；不等同于主机物理网卡流量。'
network['gridPos'] = {'x': 12, 'y': 23, 'w': 12, 'h': 8}
panels.append(network)

for id, title in {44: '容器内存：实际 / 申请 / 上限', 45: '容器 CPU：实际 / 申请 / 上限',
                  71: '容器内存用量与配置', 72: 'CPU 用量与配置（核）',
                  79: '容器内存用量与配置趋势', 80: 'CPU 用量与配置趋势（核）',
                  81: 'Pod 数量历史（含未清理对象）', 51: '命名空间资源统计',
                  85: '命名空间内存实际用量', 86: '命名空间 CPU 实际用量'}.items():
    old[id]['title'] = title
    if id in (44, 45, 71, 72, 79, 80):
        old[id]['description'] = '申请量用于调度预留，上限是容器配置，不代表实际负载。实际用量与申请量、上限分别比较。'
    if id in (85, 86):
        for t in old[id].get('targets', []):
            t['expr'] = t.get('expr', '').replace('>0.5', '').replace('>1e9', '').replace('> 0.5', '').replace('> 1e9', '')

old[108] = copy.deepcopy(old[52])
old[108]['id'] = 108
old[108]['title'] = '节点配置与资源申请明细（原始表）'
resource_details = group([44, 45, 71, 72, 79, 80, 81, 32], 31)
old[108]['gridPos'] = {'x': 0, 'y': 64, 'w': 24, 'h': 10}
resource_details.append(old[108])
panels += [row(106, '资源申请与限制明细', 31, resource_details),
           row(107, '命名空间与存储明细', 32, group([51, 92, 86, 85], 32)),
           row(49, 'Pod 资源明细', 33, group([47, 58, 27, 77, 82, 84, 83], 33, columns=1, height=9))]
containers = old[61]
containers['title'] = '容器资源明细'
containers['gridPos'] = {'x': 0, 'y': 34, 'w': 24, 'h': 1}
panels.append(containers)
d['panels'] = panels
d['links'] = []

def normalize_sources(items):
    for p in items:
        if p.get('gridPos', {}).get('y', 0) >= 15:
            p['gridPos']['y'] += 1
        if p['type'] != 'row':
            p['datasource'] = ds
        for t in p.get('targets', []):
            t['datasource'] = ds
        normalize_sources(p.get('panels', []))


normalize_sources(d['panels'])

def dense_layout():
    """Fit health, resource budgets and six trends in a desktop overview."""
    current = {p['id']: p for p in d['panels']}
    cards = [current[i] for i in range(100, 106)]
    cards[3]['title'] = '历史失败 Pod'
    cards[4]['title'] = '磁盘压力'
    cards[5]['title'] = '采集缺失'
    request_cpu = '100 * sum(kube_pod_container_resource_requests{resource="cpu",' + selected + ',' + namespace + '}) / sum(kube_node_status_allocatable{resource="cpu",' + selected + '})'
    request_mem = '100 * sum(kube_pod_container_resource_requests{resource="memory",' + selected + ',' + namespace + '}) / sum(kube_node_status_allocatable{resource="memory",' + selected + '})'
    for id, title, expr in [(110, 'CPU 申请率', request_cpu), (111, '内存申请率', request_mem)]:
        p = stat(id, title, expr, 0)
        p['fieldConfig']['defaults'].update(unit='percent', decimals=1)
        cards.append(p)
    for i, p in enumerate(cards):
        p['gridPos'] = {'x': i * 3, 'y': 0, 'w': 3, 'h': 2}
        p['options']['textSize'] = {'value': 26, 'title': 12}

    node_table = current[52]
    node_table['gridPos'] = {'x': 0, 'y': 2, 'w': 16, 'h': 9}
    node_table['options']['cellHeight'] = 'sm'
    node_table['fieldConfig']['defaults']['custom']['filterable'] = False
    node_table['fieldConfig']['defaults']['custom']['minWidth'] = 50
    short = {'就绪状态': '就绪', '磁盘状态': '磁盘', 'CPU 使用率': 'CPU',
             '内存使用率': '内存', '根盘使用率': '根盘', '运行中 Pod': 'Pod', '主机采集': '采集'}
    node_table['transformations'][-1]['options']['renameByName'].update(short)
    for item in node_table['fieldConfig']['overrides']:
        name = item['matcher']['options']
        item['matcher']['options'] = short.get(name, name)
        if name == '节点':
            for prop in item['properties']:
                if prop['id'] == 'custom.width':
                    prop['value'] = 125
    node_table['fieldConfig']['overrides'].append({
        'matcher': {'id': 'byName', 'options': '磁盘'},
        'properties': [{'id': 'custom.width', 'value': 80}]})

    budgets = []
    for id, title, x in [(45, 'CPU 分配', 16), (44, '内存分配', 20)]:
        p = old[id]
        p.update(title=title, gridPos={'x': x, 'y': 2, 'w': 4, 'h': 4}, datasource=ds)
        p['options'].update(orientation='horizontal', displayMode='basic', namePlacement='left',
                            text={'titleSize': 11, 'valueSize': 13})
        p['fieldConfig']['defaults'].update(unit='percentunit', min=0, max=1,
            color={'mode': 'palette-classic-by-name'})
        p['fieldConfig']['defaults'].pop('displayName', None)
        p['fieldConfig']['overrides'] = []
        for t, label in zip(p['targets'], ['使用', '申请', '上限']):
            t['legendFormat'] = label
            t['datasource'] = ds
            t['instant'] = True
            t['range'] = False
        budgets.append(p)

    pod_history = graph(114, '运行 / 等待 Pod 趋势', phase_count('Running'), 16, 6, 'short')
    pod_history['gridPos'] = {'x': 16, 'y': 6, 'w': 8, 'h': 5}
    pod_history['targets'][0]['legendFormat'] = '运行中'
    pod_history['targets'].append(target(phase_count('Pending'), 'B'))
    pod_history['targets'][1]['legendFormat'] = '等待中'

    main_ids = [75, 76, 73, 78, 86, 85]
    charts = []
    for i, id in enumerate(main_ids):
        p = current.get(id, old.get(id))
        p['gridPos'] = {'x': (i % 3) * 8, 'y': 11 + (i // 3) * 5, 'w': 8, 'h': 5}
        p.setdefault('options', {})['legend'] = {'displayMode': 'list', 'placement': 'bottom', 'calcs': []}
        p['options']['tooltip'] = {'mode': 'multi', 'sort': 'desc'}
        p['fieldConfig']['defaults']['color'] = {'mode': 'palette-classic-by-name'}
        p['fieldConfig']['defaults'].setdefault('custom', {}).update(lineWidth=1, fillOpacity=3)
        p['datasource'] = ds
        for t in p.get('targets', []):
            t['datasource'] = ds
        charts.append(p)

    # Expose the most useful namespace and Pod details without opening a row.
    ns = copy.deepcopy(old[51])
    ns['title'] = '命名空间资源统计'
    ns['gridPos'] = {'x': 0, 'y': 21, 'w': 11, 'h': 10}
    ns['options']['cellHeight'] = 'sm'
    ns['fieldConfig']['defaults']['custom'].update(minWidth=45)
    ns['fieldConfig']['defaults']['custom'].pop('width', None)
    ns['fieldConfig']['overrides'] = [{
        'matcher': {'id': 'byName', 'options': '空间'},
        'properties': [{'id': 'custom.minWidth', 'value': 280}, {'id': 'custom.align', 'value': 'left'}]}] + [
        {'matcher': {'id': 'byName', 'options': name},
         'properties': [{'id': 'custom.width', 'value': 50}]}
        for name in ['微服务', 'Pod', 'SVC', '配置', '密码']]
    ns['description'] = '此处 Pod 为仍保留的对象总数（包括历史失败对象）；顶部运行中和等待中按当前状态单独统计。'
    ns['datasource'] = ds
    for t in ns.get('targets', []):
        t['datasource'] = ds

    active = 'max by(namespace,pod,node) (' + info + ') and on(namespace,pod) (max by(namespace,pod)(kube_pod_status_phase{phase=~"Running|Pending"}) == 1)'
    pod_filter = ',pod=~"${Pod:regex}",container=~"${Container:regex}",container!="",container!="POD"'
    cpu_by_pod = 'sum by(namespace,pod)(max by(namespace,pod,container)(rate(container_cpu_usage_seconds_total{' + selected + ',' + namespace + pod_filter + '}[2m]))) * on(namespace,pod) group_left(node) (' + active + ')'
    leaders = 'topk(8, ' + cpu_by_pod + ')'
    mem_by_pod = 'sum by(namespace,pod)(max by(namespace,pod,container)(container_memory_working_set_bytes{' + selected + ',' + namespace + pod_filter + '})) * on(namespace,pod) group_left(node) (' + active + ')'
    pod_expr = 'label_replace((' + leaders + '), "metric", "CPU", "pod", ".*") or label_replace(((' + mem_by_pod + ') and on(namespace,pod) (' + leaders + ')), "metric", "内存", "pod", ".*")'
    pods = {'id': 112, 'type': 'table', 'title': 'CPU 用量最高的 8 个活动 Pod', 'datasource': ds,
        'description': '按近两分钟实际 CPU 用量排序；仅包含已有指标的运行或等待 Pod。命名空间、节点、Pod 和容器筛选均生效。',
        'gridPos': {'x': 11, 'y': 21, 'w': 13, 'h': 10},
        'targets': [target(pod_expr, table=True)],
        'options': {'cellHeight': 'sm', 'showHeader': True, 'sortBy': [{'displayName': 'CPU', 'desc': True}], 'footer': {'show': False}},
        'fieldConfig': {'defaults': {'noValue': '未采集', 'decimals': 2, 'custom': {'align': 'left'}}, 'overrides': [
            {'matcher': {'id': 'byName', 'options': 'CPU'}, 'properties': [{'id': 'unit', 'value': 'cores'}, {'id': 'custom.width', 'value': 85}]},
            {'matcher': {'id': 'byName', 'options': '内存'}, 'properties': [{'id': 'unit', 'value': 'bytes'}, {'id': 'custom.width', 'value': 95}]},
        ]},
        'transformations': [{'id': 'labelsToFields', 'options': {'mode': 'columns', 'valueLabel': 'metric'}},
            {'id': 'merge', 'options': {}}, {'id': 'organize', 'options': {'excludeByName': {'Time': True, 'metric': True},
                'indexByName': {'namespace': 0, 'pod': 1, 'node': 2, 'CPU': 3, '内存': 4},
                'renameByName': {'namespace': '命名空间', 'pod': 'Pod', 'node': '节点'}}}]}
    pods['targets'][0]['format'] = 'time_series'

    # Preserve every advanced panel exactly once below the dense overview.
    visible = {p['id'] for p in cards + [node_table] + budgets + [pod_history] + charts + [ns, pods]}
    rows = []
    row_y = 31
    for id in [106, 107, 49, 61]:
        p = copy.deepcopy(current[id])
        p['panels'] = [c for c in p.get('panels', []) if c['id'] not in visible]
        children_y = row_y + 1
        for i, child in enumerate(p['panels']):
            child['gridPos'] = {'x': (i % 2) * 12, 'y': children_y + (i // 2) * 7, 'w': 12, 'h': 7}
            if child['type'] == 'table':
                child['options']['cellHeight'] = 'sm'
        p['gridPos'] = {'x': 0, 'y': row_y, 'w': 24, 'h': 1}
        rows.append(p)
        row_y += 1
    d['panels'] = cards + [node_table] + budgets + [pod_history] + charts + [ns, pods] + rows


dense_layout()
d['refresh'] = '3s'
d['timezone'] = 'Asia/Shanghai'
d['description'] = '紧凑总览：8 个核心指标、完整节点表、资源预留、6 张三栏趋势图和常用明细。主机指标缺失不按零处理。'
d.setdefault('timepicker', {})['refresh_intervals'] = ['3s', '5s', '10s', '15s', '30s', '1m', '5m']
for v in d['templating']['list']:
    v['datasource'] = ds
    v['label'] = {'Node': '节点', 'NameSpace': '命名空间', 'Container': '容器', 'Pod': 'Pod'}.get(v['name'], v.get('label'))
    if v['name'] == 'origin_prometheus':
        v.update(type='constant', query='.*', current={'text': '当前集群', 'value': '.*'}, hide=2)
    else:
        v['multi'] = True
        v['current'] = {'text': ['All'], 'value': ['$__all']}
        v['refresh'] = 1

# The saved display name and UID stay exactly the same as the user's dashboard.
out = Path(__file__).resolve().parent / 'current-dashboard.json'
out.write_text(json.dumps(d, ensure_ascii=False, indent=2) + '\n')
print('Updated existing dashboard definition:', d['title'], d['uid'])
