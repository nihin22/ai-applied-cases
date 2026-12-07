"""Count sheep in an aerial photo with classic computer vision (OpenCV, no AI model).

Method
 1. Grey-scale + "top-hat" filter: keeps small bright objects (sheep) and removes the uneven background.
 2. Otsu threshold -> white blobs; small noise is removed with a morphological opening.
 3. Connected components = blobs. Touching sheep form one big blob, so each blob is counted as
    round(blob area / typical single-sheep area), where the typical area is the median of the blobs.
 4. An overlay image with every counted blob is written so the result can be checked visually.

Run:  py count_sheep.py sheep.jpg
"""
import sys

import cv2
import numpy as np

path = sys.argv[1] if len(sys.argv) > 1 else "sheep.jpg"
img = cv2.imread(path)
gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

# 1. remove background, keep small bright objects
kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25))
tophat = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kernel)
tophat = cv2.GaussianBlur(tophat, (3, 3), 0)

# 2. threshold + clean up
_, mask = cv2.threshold(tophat, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))

# 3. blobs and area-based count
n, labels, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
areas = stats[1:, cv2.CC_STAT_AREA]
min_area = 15                                         # ignore specks smaller than a fraction of a sheep
blobs = areas[areas >= min_area]
single = float(np.median(blobs))                      # typical area of one sheep
counts = np.maximum(1, np.round(blobs / single)).astype(int)
total = int(counts.sum())

# 4. overlay for visual checking
out = img.copy()
keep = np.where(areas >= min_area)[0] + 1
for lab, c in zip(keep, counts):
    x, y, w, h = stats[lab, :4]
    colour = (0, 0, 255) if c == 1 else (0, 165, 255)   # red = 1 sheep, orange = several touching sheep
    cv2.rectangle(out, (x, y), (x + w, y + h), colour, 1)
cv2.putText(out, f"Estimated sheep: {total}", (20, 60), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 0, 255), 4)
cv2.imwrite("sheep_counted.jpg", out)

print(f"Blobs found: {len(blobs)}")
print(f"Typical single-sheep area: {single:.0f} px")
print(f"Blobs counted as more than one sheep: {(counts > 1).sum()}")
print(f"Estimated number of sheep: {total}")
print("Overlay written to sheep_counted.jpg")
