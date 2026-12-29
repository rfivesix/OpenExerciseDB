const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { configurePreviewEquipment } = require("../web/gym-equipment.js");

const clip = (name) => JSON.parse(fs.readFileSync(path.join(__dirname, "../animations/clips", name), "utf8"));
const settings = { barbellPlates: 2, stackPlates: 4, dumbbellRadius: 0.13, dumbbellLength: 0.12 };

test("barbell plates are symmetric and settings do not mutate the source clip", () => {
  const source = clip("184-deadlifts.json");
  const before = JSON.stringify(source);
  const changed = configurePreviewEquipment(source, settings);
  const props = changed.setups.barbell_deadlift.props;
  for (const side of ["r", "l"]) assert.equal(props.filter((p) => /^plate_\d+_/.test(p.id) && p.id.endsWith(`_${side}`)).length, 2);
  assert.equal(JSON.stringify(source), before);
  assert.deepEqual(changed.poses, source.poses);
});

test("six plates fit on each sleeve", () => {
  const changed = configurePreviewEquipment(clip("184-deadlifts.json"), { ...settings, barbellPlates: 6 });
  const props = changed.setups.barbell_deadlift.props;
  for (const side of ["r", "l"]) {
    const plates = props.filter((p) => /^plate_\d+_/.test(p.id) && p.id.endsWith(`_${side}`));
    const sleeve = props.find((p) => p.id === `bar_sleeve_${side}`);
    assert.equal(plates.length, 6);
    const end = Math.abs(sleeve.at[0]) + sleeve.length / 2;
    assert.ok(plates.every((p) => Math.abs(p.at[0]) + p.length / 2 <= end));
  }
});

test("dumbbell dimensions are changed symmetrically", () => {
  const changed = configurePreviewEquipment(clip("567-shoulder-press-dumbbells.json"), settings);
  const heads = changed.setups.upright_bench_db.props.filter((p) => p.id.startsWith("db_head_"));
  assert.equal(heads.length, 4);
  for (const head of heads) {
    assert.equal(head.radius, 0.13);
    assert.equal(head.length, 0.12);
    assert.ok(Math.abs(Math.abs(head.at[0]) - 0.133) < 1e-10);
  }
});

test("each cable stack lifts the selected upper plates", () => {
  for (const [file, name, sides] of [
    ["660-triceps-extensions-on-cable-with-bar.json", "cable_tower_high_bar", [""]],
    ["237-fly-with-cable.json", "dual_cable_crossover", ["_r", "_l"]],
  ]) {
    const props = configurePreviewEquipment(clip(file), settings).setups[name].props;
    for (const side of sides) {
      const plates = props.filter((p) => /^stack_plate_\d+/.test(p.id) && (side ? p.id.endsWith(side) : !/[rl]$/.test(p.id)));
      assert.equal(plates.length, 20);
      assert.equal(plates.filter((p) => p.slide).length, 4);
      assert.ok(plates.filter((p) => p.slide).every((p) => p.slide.cable === (side ? `cable${side}` : "cable_main")));
    }
  }
});
