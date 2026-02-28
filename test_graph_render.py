import json
import pyqtgraph as pg
import numpy as np

def get_color_for_person(name):
    if not name: return pg.mkBrush(100, 100, 100, 200)
    h = hash(name)
    r = (h & 0xFF0000) >> 16
    g = (h & 0x00FF00) >> 8
    b = h & 0x0000FF
    r = min(255, r + 50)
    g = min(255, g + 50)
    b = min(255, b + 50)
    return pg.mkBrush(r, g, b, 200)

app = pg.mkQApp()
prefix = "march_2026"
assign_path = f"data/results/{prefix}_assignments.json"
penalties_path = f"data/results/{prefix}_penalties.json"

with open(assign_path, 'r', encoding='utf-8') as f:
    assignments = json.load(f)
with open(penalties_path, 'r', encoding='utf-8') as f:
    penalties = json.load(f)

active_nodes = set()
for gid, data in assignments.items():
    if data['assignee'] is not None:
        active_nodes.add(gid)

edges = []
edge_widths = []
edge_colors = []

for p in penalties:
    groups = p.get('groups', [])
    if not groups or len(groups) < 2:
        continue
        
    cost = p.get('cost', 1)
    import math
    width = min(6.0, max(1.0, math.log10(cost + 1) / 1.5))
    
    for i in range(len(groups) - 1):
        g1, g2 = groups[i], groups[i+1]
        active_nodes.add(g1)
        active_nodes.add(g2)
        edges.append((g1, g2))
        edge_widths.append(width)
        
        person = p.get('person_name', None)
        color = get_color_for_person(person)
        # Note: color is a QBrush. We just want RGBA
        c_obj = color.color()
        edge_colors.append((c_obj.red(), c_obj.green(), c_obj.blue(), 150))

nodes_list = list(active_nodes)
node_indices = {gid: i for i, gid in enumerate(nodes_list)}
pos = np.zeros((len(nodes_list), 2))
node_brushes = []

for i, gid in enumerate(nodes_list):
    parts = gid.split('_')
    x, y = i % 10, i // 10
    try:
        if len(parts) >= 3:
             week = int(parts[0].replace('G', ''))
             day = int(parts[1])
             x = week * 7 + day
             # Use a stable hash instead of python's randomized hash!
             y = (sum(ord(c) for c in parts[2]) * 17) % 20
    except Exception:
        pass
    pos[i] = [x, y]
    assignee = assignments.get(gid, {}).get('assignee')
    node_brushes.append(get_color_for_person(assignee))

adj_list = []
final_edge_pens = []
for j, (g1, g2) in enumerate(edges):
    if g1 in node_indices and g2 in node_indices:
        adj_list.append([node_indices[g1], node_indices[g2]])
        r, g, b, a = edge_colors[j]
        final_edge_pens.append((r, g, b, a, edge_widths[j]))

adj_array = np.array(adj_list, dtype=int) if adj_list else np.empty((0, 2), dtype=int)
if final_edge_pens:
    pen_array = np.array(final_edge_pens, dtype=[('red', np.ubyte), ('green', np.ubyte), ('blue', np.ubyte), ('alpha', np.ubyte), ('width', float)])
else:
    pen_array = None

from pyqtgraph.exporters import ImageExporter
w = pg.PlotWidget()
item = pg.GraphItem()
w.addItem(item)
item.setData(pos=pos, adj=adj_array, size=15, symbolBrush=node_brushes, symbolPen='w', pen=pen_array)

w.show()
app.processEvents()

# Export so we can see it
exporter = ImageExporter(w.plotItem)
exporter.parameters()['width'] = 800
exporter.export('graph_debug.png')
print("Exported to graph_debug.png")
