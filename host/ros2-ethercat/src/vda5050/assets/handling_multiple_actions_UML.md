 此标记下的文件是原始文件 UML 图表 handling_multiple_actions.png 已经创建。可以通过此文件中的更改来跟踪图表中的更改。

```
@startuml
skinparam dpi 400
skinparam defaultTextAlignment center
start
:AGV arrives at node \nwith multiple actions;
#lightgreen:parallel execution list = [];
#lightgreen:iterate over action list;
repeat
    if (action:\n blockingType) then (HARD)
        #lightgreen: stop driving;
        if (parallel\n execution list\n empty?) then(Yes)
        else(No)
        #lightgreen: Execute actions from\n parallel execution list;
        endif
        #lightgreen: Execute HARD action;
    else
        if () then(SOFT)
        #lightgreen: stop driving;
        else(NONE)
        endif
        #lightgreen: Add action to parallel\n execution list;
    endif
repeat while (More actions \non node?) is (Yes) not (No)
if (parallel\n execution list\n empty?) then(Yes)

else(No)
#lightgreen: Execute actions from\n parallel execution list;
endif
#lightgreen: Continue order\n handling;
@enduml
```