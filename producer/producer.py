"""
producer.py
-----------
Streams loan-application events to Azure Event Hubs through its Kafka endpoint
using confluent-kafka.
Examples
  python producer/producer.py --dry-run --minutes 1      # print events, no Azure needed
  python producer/producer.py --rate 2 --minutes 60      # real run: ~7,200 applications
Settings come from a .env file in the project root (never commit it):
  EH_NAMESPACE=ehns-loanfraud-mark
  EH_TOPIC=loan_events
  EH_CONNECTION_STRING=Endpoint=sb://....;SharedAccessKeyName=send-policy;SharedAccessKey=....
"""

import argparse
import json
import os
import time
from datetime import datetime, timezone
from dotenv import load_dotenv
from generator import EventGenerator


def build_producer():
    from confluent_kafka import Producer
    namespace = os.environ["EH_NAMESPACE"]
    conf = {
        "bootstrap.servers": f"{namespace}.servicebus.windows.net:9093",
        "security.protocol": "SASL_SSL",
        "sasl.mechanisms": "PLAIN",
        "sasl.username": "$ConnectionString",
        "sasl.password": os.environ["EH_CONNECTION_STRING"],
        "client.id": "loan-fraud-producer",
        "linger.ms": 20,
        "request.timeout.ms": 60000,
        "socket.keepalive.enable": True,
        "metadata.max.age.ms": 180000,
    }
    return Producer(conf)


def main():
    load_dotenv()
    p = argparse.ArgumentParser()
    p.add_argument("--rate", type=float, default=2.0, help="send slots per second")
    p.add_argument("--minutes", type=float, default=60)
    p.add_argument("--fraud-rate", type=float, default=0.06)
    p.add_argument("--seed", type=int, default=int(time.time()))
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    gen = EventGenerator(fraud_rate=args.fraud_rate, seed=args.seed)
    topic = os.getenv("EH_TOPIC", "loan_events")
    producer = None if args.dry_run else build_producer()
    stats = {"sent": 0, "planted": 0, "failed": 0}

    def on_delivery(err, msg):

        if err is not None:
            stats["failed"] += 1
            print(f"Delivery failed: {err}")

    end = time.time() + args.minutes * 60
    try:
        while time.time() < end:
            for event, scenario in gen.tick(datetime.now(timezone.utc)):
                payload = json.dumps(event)
                if args.dry_run:
                    print(payload if scenario is None else f"[PLANTED {scenario}] {payload}")
                else:

                    producer.produce(topic, key=event["customer"]["customer_id"], value=payload,
                                     on_delivery=on_delivery)
                    producer.poll(0)
                stats["sent"] += 1
                stats["planted"] += scenario is not None
            if stats["sent"] and stats["sent"] % 500 == 0:
                print(f"{stats['sent']:,} sent | {stats['planted']:,} planted fraud | {stats['failed']} failed")
            time.sleep(1 / args.rate)
    except KeyboardInterrupt:
        print("Stopping...")
    finally:
        if producer:
            producer.flush(30)
        print(f"Done. {stats['sent']:,} events sent, {stats['planted']:,} planted fraud, "
              f"{stats['failed']} failed. Answer key: data/planted_fraud.csv")


if __name__ == "__main__":
    main()
