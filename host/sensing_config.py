ROI = (-1000, 1000, 300, 2100)
FEATURE_VERSION = "csi4b_device2s_roi300_v2"


def in_roi(x, y):
    return ROI[0] <= x <= ROI[1] and ROI[2] <= y <= ROI[3]
