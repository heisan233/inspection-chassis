 此标记下的文件是原始文件 UML 图表 information_flow_VDA5050.png 已经创建。可以通过此文件中的更改来跟踪图表中的更改。

```
@startuml
!pragma teoz true
skinparam dpi 300
scale 0.65
skinparam defaultTextAlignment center
skinparam participantFontColor white
skinparam noteFontColor white
skinparam participantBorderColor None
skinparam ArrowThickness 2

participant "Master Control" #dodgerblue
participant "MQTT-Broker" #dodgerblue
participant AGV #dodgerblue
hide footbox




"MQTT-Broker" <- AGV: AGV state
&"Master Control" <- "MQTT-Broker":

rnote over "Master Control" #black
**Order Control**
endrnote
rnote over "Master Control" #black
Driving course
assignment
endrnote
"Master Control" -> "MQTT-Broker": Order\n(nodes and edges\n with actions)
& "MQTT-Broker" -> AGV
"MQTT-Broker" <- AGV: AGV state
&"Master Control" <- "MQTT-Broker":

"Master Control" -> "MQTT-Broker": instant action
& "MQTT-Broker" -> AGV


"Master Control" <- "MQTT-Broker": AGV state
& "MQTT-Broker" <- AGV

&rnote over "AGV" #black
carrying out
endrnote

@enduml
```