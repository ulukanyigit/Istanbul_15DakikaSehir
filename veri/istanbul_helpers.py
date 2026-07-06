import requests, certifi, time
from qgis.core import (QgsVectorLayer, QgsField, QgsFeature, QgsGeometry,
                        QgsProject, QgsVectorFileWriter, QgsPointXY)
from PyQt5.QtCore import QVariant

HEADERS = {"User-Agent": "QGIS-Istanbul-15dk-Analysis/1.0 (research project)"}


def overpass_query(tag_filters, timeout=180):
    filters_block = "\n".join(
        f"  node{tf}(area.searchArea);\n  way{tf}(area.searchArea);"
        for tf in tag_filters
    )
    query = f"""
[out:json][timeout:{timeout}];
area["name"="İstanbul"]["admin_level"="4"]->.searchArea;
(
{filters_block}
);
out center;
"""
    resp = requests.post("https://overpass-api.de/api/interpreter", data={"data": query},
                          timeout=timeout + 20, verify=certifi.where(), headers=HEADERS)
    resp.raise_for_status()
    return resp.json()


def elements_to_point_layer(data, layer_name, extra_tag_key="name"):
    layer = QgsVectorLayer("Point?crs=EPSG:4326", layer_name, "memory")
    prov = layer.dataProvider()
    prov.addAttributes([
        QgsField("osm_id", QVariant.LongLong),
        QgsField("osm_type", QVariant.String),
        QgsField("name", QVariant.String),
        QgsField("kategori", QVariant.String),
    ])
    layer.updateFields()
    feats = []
    for el in data["elements"]:
        if el["type"] == "node":
            lon, lat = el["lon"], el["lat"]
        elif "center" in el:
            lon, lat = el["center"]["lon"], el["center"]["lat"]
        else:
            continue
        tags = el.get("tags", {})
        f = QgsFeature(layer.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(lon, lat)))
        f.setAttributes([el["id"], el["type"], tags.get(extra_tag_key, ""), layer_name])
        feats.append(f)
    prov.addFeatures(feats)
    layer.updateExtents()
    return layer


def fetch_and_save(layer_name, tag_filters, base_dir, timeout=180):
    data = overpass_query(tag_filters, timeout=timeout)
    layer = elements_to_point_layer(data, layer_name)
    out_gpkg = f"{base_dir}/{layer_name}.gpkg"
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteFile
    QgsVectorFileWriter.writeAsVectorFormatV3(layer, out_gpkg, QgsProject.instance().transformContext(), opts)
    QgsProject.instance().addMapLayer(layer)
    return layer.featureCount()
