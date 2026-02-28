import pyqtgraph as pg
import numpy as np

# Create app
app = pg.mkQApp()

item = pg.GraphItem()
pos = np.array([[0,0], [1,1]])
adj = np.array([[0,1]])
try:
    item.setData(pos=pos, adj=adj, pen=[pg.mkPen('r')])
    print("setData succeeded. Now let's try to paint it.")
    # To force painting, we could add it to a view
    view = pg.GraphicsView()
    l = pg.GraphicsLayout()
    view.setCentralItem(l)
    p = l.addPlot()
    p.addItem(item)
    view.show()
    # Let it process events
    app.processEvents()
except Exception as e:
    import traceback
    traceback.print_exc()
