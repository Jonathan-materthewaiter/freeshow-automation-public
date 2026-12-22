/* Local, per-tab planning state. No exports or server writes while editing. */
const builderSession = (() => {
    const keys = { builder: 'freeshow.builder.v1', planner: 'freeshow.planner.v1' };
    function read(name) {
        try { return JSON.parse(sessionStorage.getItem(keys[name])) || null; }
        catch { return null; }
    }
    function write(name, value) {
        sessionStorage.setItem(keys[name], JSON.stringify(value));
    }
    function clear() {
        for (const key of Object.values(keys)) sessionStorage.removeItem(key);
    }
    return { read, write, clear, customId: '__custom_service__' };
})();
