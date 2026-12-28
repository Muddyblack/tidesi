import QtQuick
import QtTest
import "../hosts/kde/contents/ui" as T

TestCase {
    name: "PlasmaStream"
    T.PlasmaRunner {
        id: runner
        streamVisible: false
        cleaned: true
    }
    property var lines: []
    property string result: ""
    function done(out, err, code) {
        result = out;
    }
    function line(s) {
        lines = lines.concat([s]);
    }
    function test_unwritableStream() {
        // /dev/null is a file, so creating a stream below it always fails.
        const argv = runner.streamCommand(["sh", "-c", "printf fallback; exit 7"], "/dev/null/stream");
        let exitCode = -1;
        runner.run(argv, function (out, err, code) {
            result = out;
            exitCode = code;
        });
        tryCompare(this, "result", "fallback");
        compare(exitCode, 7);
    }
    function test_visibility() {
        const jobs = runner.jobCount;
        runner.run(["printf", "closed"], done, line);
        tryCompare(this, "result", "closed");
        compare(runner.jobCount, jobs + 1);
        compare(runner.pollCount, 0);
        runner.streamVisible = true;
        runner.run(["sh", "-c", "echo 'ü🙂'; sleep 1.2; echo '東京'; sleep 1.3; echo final"], done, line);
        tryCompare(this, "result", "ü🙂\n東京\nfinal\n", 7500);
        compare(lines, ["ü🙂", "東京"]);
    }
}
