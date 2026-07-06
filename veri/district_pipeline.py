import time
import json
import math
import csv
import requests
import certifi
from collections import defaultdict

from qgis.core import (QgsVectorLayer, QgsField, QgsFeature, QgsGeometry, QgsPointXY,
                        QgsProject, QgsVectorFileWriter, QgsCoordinateReferenceSystem,
                        QgsCoordinateTransform, QgsRectangle)
from qgis.analysis import QgsVectorLayerDirector, QgsGraphBuilder, QgsGraphAnalyzer, QgsNetworkDistanceStrategy
from PyQt5.QtCore import QVariant
from shapely import wkt as shapely_wkt
from shapely.geometry import Point

HEADERS = {"User-Agent": "QGIS-Istanbul-15dk-Analysis/1.0 (research project)"}
WALK_SPEED_M_PER_MIN = 5000 / 60

WEIGHTS = {
    'poi_gida': 0.18, 'poi_saglik': 0.18, 'poi_egitim': 0.13, 'yuksek_kapasite': 0.15,
    'poi_otobus_duragi': 0.06, 'poi_yesil_alan': 0.13, 'poi_gunluk_hizmet': 0.05, 'poi_sosyal_kulturel': 0.12
}
CAPS = {
    'poi_gida': 20, 'poi_saglik': 20, 'poi_egitim': 20, 'yuksek_kapasite': 15,
    'poi_otobus_duragi': 25, 'poi_yesil_alan': 25, 'poi_gunluk_hizmet': 25, 'poi_sosyal_kulturel': 25
}
CATEGORIES = ['poi_gida', 'poi_saglik', 'poi_egitim', 'poi_metro_tramvay_temiz', 'poi_metrobus',
              'poi_otobus_duragi', 'poi_yesil_alan', 'poi_gunluk_hizmet', 'poi_sosyal_kulturel']


def overpass_roads_query(bbox_str, timeout=150, max_retries=4):
    query = f"""
[out:json][timeout:{timeout}];
(
  way["highway"~"^(footway|path|pedestrian|residential|living_street|service|unclassified|tertiary|secondary|primary|steps|track|cycleway)$"]({bbox_str});
);
out geom;
"""
    for attempt in range(max_retries):
        try:
            resp = requests.post("https://overpass-api.de/api/interpreter", data={'data': query},
                                  timeout=timeout + 30, verify=certifi.where(), headers=HEADERS)
            if resp.status_code == 429:
                time.sleep(20 + attempt * 15)
                continue
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            if attempt == max_retries - 1:
                raise
            time.sleep(15 + attempt * 10)
    raise RuntimeError("Overpass sorgusu başarısız oldu (retry limiti)")


def build_road_layer(data, name):
    layer = QgsVectorLayer('LineString?crs=EPSG:4326', name, 'memory')
    prov = layer.dataProvider()
    prov.addAttributes([QgsField('osm_id', QVariant.LongLong)])
    layer.updateFields()
    feats = []
    for el in data.get('elements', []):
        if el.get('type') != 'way' or 'geometry' not in el:
            continue
        coords = [QgsPointXY(pt['lon'], pt['lat']) for pt in el['geometry']]
        if len(coords) < 2:
            continue
        f = QgsFeature(layer.fields())
        f.setGeometry(QgsGeometry.fromPolylineXY(coords))
        f.setAttributes([el['id']])
        feats.append(f)
    prov.addFeatures(feats)
    layer.updateExtents()
    return layer


def generate_grid_points(poly_shapely, target_n):
    minx, miny, maxx, maxy = poly_shapely.bounds
    area = poly_shapely.area
    if target_n <= 1:
        c = poly_shapely.centroid
        return [c] if poly_shapely.contains(c) else [poly_shapely.representative_point()]
    spacing = math.sqrt(area / target_n)
    pts = []
    for attempt in range(6):
        pts = []
        x = minx + spacing / 2
        while x < maxx:
            y = miny + spacing / 2
            while y < maxy:
                p = Point(x, y)
                if poly_shapely.contains(p):
                    pts.append(p)
                y += spacing
            x += spacing
        if len(pts) >= target_n * 0.6:
            return pts
        spacing *= 0.7
    return pts if pts else [poly_shapely.representative_point()]


def process_district(ilce_adi, mahalle_layer, ilce_layer, poi_layers_by_cat, base_dir,
                      project, transform_to_m, transform_to_wgs, log=print):
    t0 = time.time()

    ilce_feat = None
    for f in ilce_layer.getFeatures():
        if f['ilce_adi'] == ilce_adi:
            ilce_feat = f
            break
    if ilce_feat is None:
        log(f"[{ilce_adi}] İlçe bulunamadı, atlanıyor")
        return None

    bbox = ilce_feat.geometry().boundingBox()
    buf = 0.02
    bbox_str = f"{bbox.yMinimum()-buf},{bbox.xMinimum()-buf},{bbox.yMaximum()+buf},{bbox.xMaximum()+buf}"
    bbox_rect = QgsRectangle(bbox.xMinimum()-buf, bbox.yMinimum()-buf, bbox.xMaximum()+buf, bbox.yMaximum()+buf)

    mahalleler = [f for f in mahalle_layer.getFeatures() if f['ilce_adi'] == ilce_adi]
    if not mahalleler:
        log(f"[{ilce_adi}] Mahalle bulunamadı, atlanıyor")
        return None

    # 1) Yol ağı
    data = overpass_roads_query(bbox_str)
    road_layer = build_road_layer(data, f"yol_{ilce_adi}")
    log(f"[{ilce_adi}] [{time.time()-t0:.0f}s] Yol ağı: {road_layer.featureCount()} segment")

    if road_layer.featureCount() == 0:
        log(f"[{ilce_adi}] Yol ağı boş, atlanıyor")
        return None

    # 2) Örnekleme noktaları (mahalle poligonlarını metrik CRS'e çevirip grid üret)
    sampling_records = []
    mahalle_geoms_m = {}
    for f in mahalleler:
        geom_m = QgsGeometry(f.geometry())
        geom_m.transform(transform_to_m)
        mahalle_geoms_m[f['mahalle_adi']] = geom_m
        poly_shapely = shapely_wkt.loads(geom_m.asWkt())
        area_km2 = poly_shapely.area / 1_000_000
        target_n = max(1, min(6, round(area_km2 / 0.3)))
        pts = generate_grid_points(poly_shapely, target_n)
        for p in pts:
            sampling_records.append((f['mahalle_adi'], p.x, p.y))

    sampling_points_m = [QgsPointXY(x, y) for (_, x, y) in sampling_records]
    log(f"[{ilce_adi}] [{time.time()-t0:.0f}s] Örnekleme noktası: {len(sampling_points_m)}")

    # 3) POI'leri bbox'a göre filtrele ve metrik CRS'e çevir
    poi_points_by_cat = {}
    for cat, layer in poi_layers_by_cat.items():
        pts = []
        for f in layer.getFeatures():
            pt = f.geometry().asPoint()
            if bbox_rect.contains(pt):
                g = QgsGeometry.fromPointXY(pt)
                g.transform(transform_to_m)
                pts.append(g.asPoint())
        poi_points_by_cat[cat] = pts

    # 4) Graf kur
    all_points = list(sampling_points_m)
    cat_ranges = {}
    idx = len(all_points)
    for cat, pts in poi_points_by_cat.items():
        cat_ranges[cat] = (idx, idx + len(pts))
        all_points.extend(pts)
        idx += len(pts)

    dst_crs = QgsCoordinateReferenceSystem('EPSG:32635')
    director = QgsVectorLayerDirector(road_layer, -1, '', '', '', QgsVectorLayerDirector.DirectionBoth)
    director.addStrategy(QgsNetworkDistanceStrategy())
    builder = QgsGraphBuilder(dst_crs)
    tied_points = director.makeGraph(builder, all_points)
    graph = builder.graph()
    vertex_ids = [graph.findVertex(tp) for tp in tied_points]
    log(f"[{ilce_adi}] [{time.time()-t0:.0f}s] Graf: {graph.vertexCount()} vertex, {graph.edgeCount()} edge")

    cat_vertex_ids = {cat: [vertex_ids[i] for i in range(start, end)] for cat, (start, end) in cat_ranges.items()}

    # 5) Dijkstra
    results_per_point = []
    for i, (mahalle_adi, x, y) in enumerate(sampling_records):
        start_vertex = vertex_ids[i]
        if start_vertex < 0:
            continue
        tree, cost = QgsGraphAnalyzer.dijkstra(graph, start_vertex, 0)
        point_times = {}
        for cat, vids in cat_vertex_ids.items():
            min_dist = None
            for vid in vids:
                if vid < 0 or vid >= len(cost):
                    continue
                c = cost[vid]
                if c == float('inf') or c < 0:
                    continue
                if min_dist is None or c < min_dist:
                    min_dist = c
            point_times[cat] = (min_dist / WALK_SPEED_M_PER_MIN) if min_dist is not None else None
        results_per_point.append((mahalle_adi, point_times))
    log(f"[{ilce_adi}] [{time.time()-t0:.0f}s] Dijkstra tamamlandı ({len(results_per_point)} nokta)")

    # 6) Skorlama
    for (mahalle_adi, t) in results_per_point:
        vals = [v for v in [t.get('poi_metro_tramvay_temiz'), t.get('poi_metrobus')] if v is not None]
        t['yuksek_kapasite'] = min(vals) if vals else None

    by_mahalle = defaultdict(lambda: defaultdict(list))
    for (mahalle_adi, t) in results_per_point:
        for cat in WEIGHTS:
            v = t.get(cat)
            if v is not None:
                by_mahalle[mahalle_adi][cat].append(v)

    def score_from_time(t, cap):
        if t is None:
            return 0.0
        return max(0.0, 100.0 * (1 - t / cap))

    mahalle_results = {}
    for mahalle_adi, cat_lists in by_mahalle.items():
        avg_times = {cat: (sum(vals) / len(vals) if vals else None) for cat, vals in cat_lists.items()}
        scores = {cat: score_from_time(avg_times.get(cat), CAPS[cat]) for cat in WEIGHTS}
        composite = sum(scores[cat] * WEIGHTS[cat] for cat in WEIGHTS) / sum(WEIGHTS.values())

        if composite >= 80: grup_a = '15 Dakikalık Mahalle'
        elif composite >= 60: grup_a = '20 Dakikalık Mahalle'
        elif composite >= 40: grup_a = '30 Dakikalık Mahalle'
        else: grup_a = '30+ Dakikalık Mahalle'

        vals = [v for v in [avg_times.get('yuksek_kapasite'), avg_times.get('poi_otobus_duragi')] if v is not None]
        toplu_tasima_time = min(vals) if vals else None
        temel_times = [avg_times.get('poi_gida'), avg_times.get('poi_saglik'), avg_times.get('poi_egitim'), toplu_tasima_time]
        temel_times = [x for x in temel_times if x is not None]
        worst_time = max(temel_times) if temel_times else 999
        if worst_time <= 10: grup_b = '10 Dakikalık Mahalle'
        elif worst_time <= 20: grup_b = '20 Dakikalık Mahalle'
        else: grup_b = '20+ Dakikalık Mahalle'

        mahalle_results[mahalle_adi] = {
            'ilce_adi': ilce_adi, 'avg_times': avg_times, 'scores': scores, 'composite': composite,
            'grup_a': grup_a, 'grup_b': grup_b, 'worst_temel_time': worst_time
        }

    out_path = f'{base_dir}/sonuc_{ilce_adi}.json'
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(mahalle_results, f, ensure_ascii=False, indent=2)

    log(f"[{ilce_adi}] [{time.time()-t0:.0f}s] TAMAMLANDI. {len(mahalle_results)} mahalle skorlandı -> {out_path}")
    return mahalle_results
