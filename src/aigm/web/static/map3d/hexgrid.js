// Flat-topped hexes in columns, odd columns half a hex lower: the same layout as
// aigm.core.hexes. A hex is named by column and row from 1, two digits each ("0712").

const S3 = Math.sqrt(3);

export class HexGrid {
  constructor(cols, rows) {
    this.cols = cols;
    this.rows = rows;
    this.width = 1.5 * cols + 0.5; // hex radius is 1 world unit
    this.height = S3 * (rows + 0.5);
  }

  id(col, row) {
    return String(col + 1).padStart(2, "0") + String(row + 1).padStart(2, "0");
  }

  parse(id) {
    return [parseInt(id.slice(0, 2), 10) - 1, parseInt(id.slice(2), 10) - 1];
  }

  inside(col, row) {
    return col >= 0 && row >= 0 && col < this.cols && row < this.rows;
  }

  centre(col, row) {
    return [1 + 1.5 * col, S3 * (row + 0.5 + 0.5 * (col & 1))];
  }

  // The hex under a world point (it may lie outside the grid).
  at(x, z) {
    const q = (x - 1) / 1.5;
    const col0 = Math.round(q);
    let best = null;
    let bestD = Infinity;
    for (let col = col0 - 1; col <= col0 + 1; col++) {
      const row0 = Math.round(z / S3 - 0.5 - 0.5 * (col & 1));
      for (let row = row0 - 1; row <= row0 + 1; row++) {
        const [cx, cz] = this.centre(col, row);
        const d = (cx - x) ** 2 + (cz - z) ** 2;
        if (d < bestD) {
          bestD = d;
          best = [col, row];
        }
      }
    }
    return best;
  }

  neighbours(col, row) {
    const down = col & 1;
    return [
      [col, row - 1],
      [col + 1, row - 1 + down],
      [col + 1, row + down],
      [col, row + 1],
      [col - 1, row + down],
      [col - 1, row - 1 + down],
    ];
  }

  // A place's spot on the picture, in percent, as a world point.
  fromPercent(px, py) {
    return [(px / 100) * this.width, (py / 100) * this.height];
  }
}
