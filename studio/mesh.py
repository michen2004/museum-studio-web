import os

os.environ.setdefault("MPLCONFIGDIR", os.path.abspath("mpl"))
import cv2, mediapipe as mp, numpy as np, sys
from pathlib import Path

cv2.setNumThreads(1)


def analyze(i, p):
    v = cv2.VideoCapture(str(p))
    frames = []
    with mp.solutions.face_mesh.FaceMesh(
        static_image_mode=False,
        max_num_faces=2,
        min_detection_confidence=0.33,
        min_tracking_confidence=0.42,
    ) as model:
        while 1:
            ok, f = v.read()
            if not ok:
                break
            H, W = f.shape[:2]
            coords = []
            parts = [(0, W)] if i not in [5, 6, 7, 8, 9] else [(0, int(0.57 * W)), (int(0.43 * W), W)]
            for x0, x1 in parts:
                m = model.process(cv2.cvtColor(f[:, x0:x1], cv2.COLOR_BGR2RGB))
                for face in m.multi_face_landmarks or []:
                    xy = np.array([[x0 + l.x * (x1 - x0), l.y * H] for l in face.landmark])
                    dist = lambda a, b: np.linalg.norm(xy[a] - xy[b])
                    if len(parts) > 1 and (
                        (x0 == 0 and xy[1, 0] > W * 0.53) or (x0 > 0 and xy[1, 0] < 0.47 * W)
                    ):
                        continue
                    coords.append(
                        [
                            *xy[1],
                            dist(13, 14) / max(dist(61, 291), 1),
                            dist(33, 263),
                            dist(159, 145) / max(1, dist(33, 133)),
                            *xy[13],
                            *xy[10],
                            *xy[152],
                            *xy[33],
                            *xy[263],
                            *xy[61],
                            *xy[291],
                            *xy[14],
                            *xy[234],
                            *xy[454],
                            *xy[2],
                            *xy[168],
                        ]
                    )
            frames.append(coords)
    v.release()
    out = np.full((len(frames), 3, 29), np.nan)
    for q, c in enumerate(frames):
        for j, sub in enumerate([c, [z for z in c if z[0] < W * 0.5], [z for z in c if z[0] >= W * 0.5]]):
            if len(sub) == 1:
                out[q, j] = sub[0]
    if "--smooth" in sys.argv:
        valid = np.flatnonzero(np.isfinite(out[:, 0, 0]))
        for a, b in zip(valid, valid[1:]):
            if 1 < b - a <= 4 and np.linalg.norm(out[b, 0, :2] - out[a, 0, :2]) < 20:
                for k in range(a + 1, b):
                    out[k, 0] = out[a, 0] + (out[b, 0] - out[a, 0]) * ((k - a) / (b - a))
    np.save(sys.argv[2], out)
    return out


if __name__ == "__main__":
    if "--detect" in sys.argv:
        import json

        with mp.solutions.face_detection.FaceDetection(
            model_selection=1, min_detection_confidence=0.46
        ) as model:
            f = cv2.imread(sys.argv[1])
            if f is None:
                raise ValueError("首帧无法读取")
            result = model.process(cv2.cvtColor(f, cv2.COLOR_BGR2RGB))
            boxes = []
            for face in result.detections or []:
                b = face.location_data.relative_bounding_box
                boxes.append([b.xmin, b.ymin, b.width, b.height])
        Path(sys.argv[2]).write_text(json.dumps(boxes))
    else:
        analyze(0, Path(sys.argv[1]))
