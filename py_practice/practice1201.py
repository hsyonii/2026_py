from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from fastapi import FastAPI, HTTPException, UploadFile


MODEL_PATH = Path(__file__).with_name("best.onnx")
IMAGE_SIZE = 640
HELMET_CLASS_ID = 0  # best.onnx의 클래스 목록에서 helmet에 해당
MIN_CONFIDENCE = 0.25


app = FastAPI(title="헬멧 개수 검출 API")
detector = ort.InferenceSession(str(MODEL_PATH), providers=["CPUExecutionProvider"])


def preprocess(image: np.ndarray) -> np.ndarray:
    height = image.shape[0]
    width = image.shape[1]

    # 긴 변을 640픽셀에 맞추고, 두 변에 같은 배율을 적용한다.
    longest_side = max(height, width)
    scale = IMAGE_SIZE / longest_side
    new_width = max(1, round(width * scale))
    new_height = max(1, round(height * scale))
    resized = cv2.resize(image, (new_width, new_height))

    # YOLO의 회색 여백 값으로 640×640 배경을 만든다.
    canvas_shape = (IMAGE_SIZE, IMAGE_SIZE, 3)
    canvas = np.full(canvas_shape, 114, dtype=np.uint8)
    left = (IMAGE_SIZE - new_width) // 2
    top = (IMAGE_SIZE - new_height) // 2
    right = left + new_width
    bottom = top + new_height

    # 회색 배경의 가운데에 크기를 조절한 사진을 넣는다.
    canvas[top:bottom, left:right] = resized

    rgb_image = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)
    normalized_image = rgb_image.astype(np.float32) / 255.0

    # (높이, 너비, 채널)에서 (채널, 높이, 너비)로 순서를 바꾼다.
    channels_first = normalized_image.transpose(2, 0, 1)

    # 앞에 사진 개수 차원을 추가해 (1, 3, 640, 640)으로 만든다.
    return np.expand_dims(channels_first, axis=0)


@app.post("/helmet-count")
def count_helmets(file: UploadFile) -> dict[str, int]:
    image_bytes = file.file.read()
    if not image_bytes:
        raise HTTPException(status_code=400, detail="빈 파일입니다.")

    encoded_image = np.frombuffer(image_bytes, dtype=np.uint8)
    try:
        image = cv2.imdecode(encoded_image, cv2.IMREAD_COLOR)
    except cv2.error as exc:
        raise HTTPException(status_code=400, detail="읽을 수 없는 이미지입니다.") from exc
    if image is None:
        raise HTTPException(status_code=400, detail="읽을 수 없는 이미지입니다.")

    model_input = preprocess(image)
    model_inputs = {"images": model_input}
    model_outputs = detector.run(None, model_inputs)
    detections = model_outputs[0][0]  # 첫 번째 출력에서 첫 번째 사진의 검출 결과를 꺼낸다.

    # 모델에 NMS가 포함되어 있다. 출력 순서는 x1, y1, x2, y2, 신뢰도, 클래스 ID다.
    helmet_count = 0
    for detection in detections:
        confidence = detection[4]
        class_id = detection[5]
        is_helmet = class_id == HELMET_CLASS_ID
        has_enough_confidence = confidence >= MIN_CONFIDENCE
        if is_helmet and has_enough_confidence:
            helmet_count += 1

    return {"helmet_count": helmet_count}
