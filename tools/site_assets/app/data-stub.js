/* Empty containers for what the mock's scripts expect to find; live.js fills them from the live data. */
const localToday = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };   // this computer's date, not the server's or UTC
const REAL = { today: localToday(), tasks: [], overdue: 0, dueToday: 0 };
const EXTRA = { week: [], carried: 0, sugg: [], archN: 0, arch: [] };
const STORIES = [];
var UJ = "";
const GROWD = [];
const DECLINED = [];
