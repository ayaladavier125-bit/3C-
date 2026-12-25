"""Phase 4.3: 实时商情告警流消费与窗口聚合任务（支持 Kafka 实时流与 Spark Structured Streaming 接入）。"""
from __future__ import annotations

import argparse
import json
import os
import time

from alert_sink import MIN_WINDOW_REVIEWS, process_review_window_batch


def run_kafka_consumer(bootstrap_servers: str, topic: str, group_id: str = "amazon3c-alert-consumer") -> None:
    from kafka import KafkaConsumer  # type: ignore

    print(f"[streaming] 启动实时消费者: brokers={bootstrap_servers} topic={topic}")
    consumer = KafkaConsumer(
        topic,
        bootstrap_servers=bootstrap_servers,
        group_id=group_id,
        auto_offset_reset="latest",
        value_deserializer=lambda m: json.loads(m.decode("utf-8")),
        consumer_timeout_ms=5000,
    )

    buffer_by_sku: dict[str, list[dict]] = {}
    last_flush = time.monotonic()

    while True:
        try:
            for msg in consumer:
                ev = msg.value
                sku = str(ev.get("sku_id", "")).upper()
                if not sku:
                    continue
                buffer_by_sku.setdefault(sku, []).append(ev)
                if len(buffer_by_sku[sku]) >= 5:
                    res = process_review_window_batch(buffer_by_sku.pop(sku), data_source="stream_live")
                    print(f"[streaming] 窗口触发评估 sku={sku}: {res}")
            # 定期冲刷满足最小门槛的微批窗口
            if time.monotonic() - last_flush >= 5.0:
                for sku in list(buffer_by_sku.keys()):
                    if len(buffer_by_sku[sku]) >= MIN_WINDOW_REVIEWS:
                        res = process_review_window_batch(buffer_by_sku.pop(sku), data_source="stream_live")
                        print(f"[streaming] 定时冲刷评估 sku={sku}: {res}")
                last_flush = time.monotonic()
        except Exception as exc:
            print(f"[streaming] 消费异常，2s 后重试: {exc}")
            time.sleep(2.0)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["kafka"], default="kafka")
    parser.add_argument("--bootstrap-servers", default=os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092"))
    parser.add_argument("--topic", default=os.getenv("KAFKA_TOPIC", "amazon_reviews_stream"))
    args = parser.parse_args()
    run_kafka_consumer(args.bootstrap_servers, args.topic)


if __name__ == "__main__":
    main()
