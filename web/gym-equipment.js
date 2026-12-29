/* Temporary preview settings. The source clips are never modified. */
function configurePreviewEquipment(motion, settings) {
  const copy = structuredClone(motion);
  for (const [name, setup] of Object.entries(copy.setups || {})) {
    let props = setup.props;
    if (name === "barbell_deadlift" || name === "barbell_deadlift_deficit" || name === "barbell_squat" || name === "incline_bench_bb") {
      props = props.filter((p) => !p.id.startsWith("plate_"));
      for (const [side, sign] of [["r", -1], ["l", 1]]) {
        for (let i = 0; i < settings.barbellPlates; i++) {
          props.push({ id: `plate_${i + 1}_${side}`, kind: "cylinder", attach: ["palm_r", "palm_l"],
            at: [sign * (0.706 + i * 0.052), 0, 0], axis: "x", radius: 0.225,
            length: 0.05, finish: "rubber", edge: 0.006 });
        }
      }
    }
    if (["dumbbells_pair", "incline_bench_db", "upright_bench_db", "dumbbell_sumo_vertical"].includes(name)) {
      const handleHalf = name === "dumbbell_sumo_vertical" ? 0.098 : 0.073;
      for (const prop of props.filter((p) => p.id.startsWith("db_head_"))) {
        const sign = prop.at[0] < 0 ? -1 : 1;
        prop.radius = settings.dumbbellRadius;
        prop.length = settings.dumbbellLength;
        prop.at[0] = sign * (handleHalf + prop.length / 2);
      }
    }
    if (name === "cable_tower_high_bar" || name.startsWith("dual_cable_crossover")) {
      const sides = name === "dual_cable_crossover_single" ? ["_r"] : name.startsWith("dual_cable_crossover") ? ["_r", "_l"] : [""];
      for (const side of sides) {
        const cable = side ? `cable${side}` : "cable_main";
        for (let i = 1; i <= 20; i++) {
          const plate = props.find((p) => p.id === `stack_plate_${i}${side}`);
          if (!plate) continue;
          if (i > 20 - settings.stackPlates) {
            plate.slide = { cable, axis: "y", ratio: side ? 0.45 : 0.5,
              rest: side ? 0.45 : 0.68, max: side ? 0.72 : 0.75 };
          } else delete plate.slide;
        }
      }
    }
    setup.props = props;
  }
  return copy;
}

if (typeof module !== "undefined") module.exports = { configurePreviewEquipment };
