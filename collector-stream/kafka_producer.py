"""Phase 4.3: 双模式实时评论流 Producer（支持 Kafka 推流与危机注入演练）。

用法示例：
  # 1) 危机演练模式（向 Kafka amazon_reviews_stream 推送浓缩 1 星差评流）
  python collector-stream/kafka_producer.py --inject-crisis SIM-002

  # 2) 免 Kafka 直连验证模式（直接跑同一套 NEG_RATE_V1 + ONNX 入库链路）
  python collector-stream/kafka_producer.py --inject-crisis SIM-002 --direct-sink
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
import uuid

from alert_sink import process_review_window_batch


def build_crisis_events(sku_id: str) -> list[dict]:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    batch_tag = uuid.uuid4().hex[:8].upper()
    texts = [
        (1, "The box arrived crushed and the charger refuses to charge my phone."),
        (1, "Outer carton was smashed flat during shipping and inner tray cracked."),
        (1, "Packaging arrived completely torn open with zero protective foam."),
        (1, "Charger stopped working after ten minutes and got very hot."),
        (5, "Fast delivery and works well so far."),
    ]
    events = []
    for idx, (rating, text) in enumerate(texts, start=1):
        events.append(
            {
                "review_id": f"CRISIS-{batch_tag}-{idx}",
                "external_review_id": f"CRISIS-EXT-{batch_tag}-{idx}",
                "sku_id": sku_id.upper(),
                "rating": rating,
                "review_text": text,
                "reviewed_at": (now - timedelta(minutes=30 - idx * 3)).isoformat(),
            }
        )
    return events


def main() -> None:
    parser = argparse.ArgumentParser(description="Amazon 3C 实时评论流 Producer")
    parser.add_argument("--inject-crisis", type=str, default="", help="指定触发危机演练的 SKU（如 SIM-002）")
    parser.add_argument("--bootstrap-servers", type=str, default=os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092"))
    parser.add_argument("--topic", type=str, default=os.getenv("KAFKA_TOPIC", "amazon_reviews_stream"))
    parser.add_argument("--direct-sink", action="store_true", help="跳过 Kafka，直接调用 alert_sink 完成闭环验证")
    args = parser.parse_args()

    sku_id = (args.inject_crisis or "SIM-002").upper()
    events = build_crisis_events(sku_id)

    if args.direct_sink:
        res = process_review_window_batch(events, data_source="stream_replay")
        print(json.dumps(res, ensure_ascii=False))
        return

    from kafka import KafkaProducer  # type: ignore

    producer = KafkaProducer(
        bootstrap_servers=args.bootstrap_servers,
        value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8"),
    )
    for ev in events:
        producer.send(args.topic, value=ev)
    producer.flush()
    producer.close()
    print(f"[producer] 已向 Kafka Topic `{args.topic}` 推送 {len(events)} 条 {sku_id} 危机演练评论。")


if __name__ == "__main__":
    main()
