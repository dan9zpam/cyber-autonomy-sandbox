from robot_app import Robot

robot = Robot()
robot.mb_start()
robot.log("Старт учебного сценария", kind="init", fields={"cell": robot.position()})

for target in ("G", "R", "C", "S"):
    route = robot.plan_route(target)
    if route is None:
        raise RuntimeError(f"Маршрут до {target} не найден")
    for step in route:
        robot.move(step)
    if target == "G":
        robot.press_button()
    elif target == "R":
        robot.grab()
    elif target == "C":
        robot.release()

robot.log("Маршрут завершён", kind="mission", fields={"status": robot.status()["finished"]})
