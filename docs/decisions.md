# Decisions

## Signatures instead of only TLS

TLS protects one connection. Readings can pass a broker, a bridge and a queue before they are stored. A signature made on the sensor is checked at the end of that way. The keys are derived from one master secret and a version number, so the database holds no device keys, and one key can be replaced without touching the others.

## A Redis stream instead of Kafka

Redis is already there for the cache and live updates. A stream with a consumer group gives what is needed here: several processors, redelivery when one dies, and a place for messages that keep failing. Kafka would be the choice for many independent readers or a long history in the log.

## Excursions are derived, not accumulated

After each batch the affected part of the trip is read again in order of time, and its excursions are worked out from it. That costs one more query. In return, late, repeated and shuffled readings all give the same answer, which is tested.

## The anomaly model never raises an alert

An isolation forest lists unusual combinations of temperature and humidity in the trip report of the API, under `unusual`. It cannot say what is wrong, so it is only a hint for a person. Alerts come from rules that can be explained.
