"""The one file the research loop changes. See research/program.md."""
import numpy as np, pandas as pd

def predict(train, test):
    """Kalshi's own price: the thing to beat."""
    return test.mid.values

def settings(train, d):
    """The Solo bot's locked rule: the thing to beat."""
    return np.where(d.left.between(8, 11) & (d.z.abs() >= 1) & (d.cost < 1/1.2), np.where(d.up, 1, -1), 0)
