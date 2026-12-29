import json

from helpers import MARKETPLACE, PLUGIN, RepoCase, agent, manifest, marketplace, skill

HOOKS = "hooks/hooks.json"


def events(command: str = "true", event: str = "Stop", **handler) -> dict:
    """A map of events with one command hook."""
    return {event: [{"hooks": [{"type": "command", "command": command, **handler}]}]}


def hooks_file(value: dict) -> str:
    return json.dumps({"hooks": value})


class SourceTests(RepoCase):
    def commands(self, files: dict[str, str]) -> list[str]:
        return [hook.command for hook in self.plugin(files).hooks]

    def test_the_default_file_is_read(self):
        found = self.commands({HOOKS: hooks_file(events("a"))})

        self.assertEqual(found, ["a"])

    def test_the_manifest_adds_a_path_and_a_map_in_a_list(self):
        listed = ["./config/more.json", events("c")]

        found = self.commands(
            {
                PLUGIN: manifest(hooks=listed),
                HOOKS: hooks_file(events("a")),
                "config/more.json": hooks_file(events("b")),
            }
        )

        self.assertEqual(found, ["a", "b", "c"])

    def test_listing_the_default_file_does_not_count_it_twice(self):
        model = self.read(
            {PLUGIN: manifest(hooks="./hooks/hooks.json"), HOOKS: hooks_file(events("a"))}
        )

        self.assertEqual([h.command for h in model.plugins[0].hooks], ["a"])
        self.assertIn("loaded without being listed", self.problems(model)[0][1])

    def test_the_entry_replaces_the_manifest_for_the_events_it_declares(self):
        listed = {**events("manifest stop"), **events("manifest start", "SessionStart")}
        entry = {"name": "demo", "source": "./", "hooks": events("entry stop")}

        model = self.read(
            {MARKETPLACE: marketplace(entry), PLUGIN: manifest(hooks=listed)},
        )

        found = [hook.command for hook in model.plugins[0].hooks]
        self.assertEqual(found, ["manifest start", "entry stop"])

    def test_a_path_outside_the_plugin_is_reported_and_not_read(self):
        model = self.read({PLUGIN: manifest(hooks="../outside.json")})

        self.assertEqual(model.plugins[0].hooks, [])
        self.assertIn("not inside the plugin", self.problems(model)[0][1])

    def test_a_skill_keeps_the_hooks_of_its_front_matter(self):
        text = skill().replace(
            "---\n\n",
            'hooks:\n  Stop:\n    - hooks:\n        - type: command\n          command: "a"\n---\n\n',
            1,
        )

        plugin = self.plugin({"skills/brew/SKILL.md": text})

        self.assertEqual([hook.command for hook in plugin.skills[0].hooks], ["a"])
        self.assertEqual(plugin.hooks, [])

    def test_the_hooks_of_an_agent_are_ignored(self):
        extra = "hooks:\n  Stop:\n    - hooks:\n        - type: command\n          command: a\n"

        model = self.read({PLUGIN: manifest(), "agents/grinder.md": agent(extra=extra)})

        self.assertNotIn("hooks", json.dumps(model.to_dict()))
        self.assertEqual(self.problems(model), [])


class MalformedTests(RepoCase):
    def test_a_file_that_is_not_json_is_reported_and_the_reading_goes_on(self):
        model = self.read({PLUGIN: manifest(), HOOKS: "{", "skills/brew/SKILL.md": skill()})

        self.assertEqual(model.plugins[0].hooks, [])
        self.assertEqual(len(model.plugins[0].skills), 1)
        self.assertEqual(self.problems(model)[0][0], HOOKS)

    def test_a_file_of_another_shape_has_no_hooks(self):
        model = self.read({PLUGIN: manifest(), HOOKS: '{"modules": ["a.js"]}'})

        self.assertEqual(model.plugins[0].hooks, [])
        self.assertEqual(self.problems(model), [])

    def test_each_bad_part_is_reported_and_the_others_are_kept(self):
        bad = {
            "A": "text",
            "B": [{"matcher": "x"}],
            "C": [{"matcher": 3, "hooks": []}],
            "D": [{"hooks": [{"command": "no type"}, "text"]}],
            **events("kept"),
        }

        model = self.read({PLUGIN: manifest(), HOOKS: hooks_file(bad)})

        self.assertEqual([h.command for h in model.plugins[0].hooks], ["kept"])
        self.assertEqual(len(self.problems(model)), 4)

    def test_an_unknown_event_and_type_are_kept_as_written(self):
        value = {"Later": [{"hooks": [{"type": "telepathy", "to": "x"}]}]}

        hook = self.plugin({HOOKS: hooks_file(value)}).hooks[0]

        self.assertEqual(
            (hook.event, hook.type, hook.settings), ("Later", "telepathy", (("to", "x"),))
        )


class DeclarationTests(RepoCase):
    def test_an_empty_list_of_the_entry_still_replaces_the_event(self):
        entry = {"name": "demo", "source": "./", "hooks": {"Stop": []}}

        model = self.read({MARKETPLACE: marketplace(entry), PLUGIN: manifest(hooks=events("a"))})

        self.assertEqual(model.plugins[0].hooks, [])

    def test_a_path_listed_twice_is_read_once(self):
        listed = ["./more.json", "./more.json"]

        plugin = self.plugin({PLUGIN: manifest(hooks=listed), "more.json": hooks_file(events("a"))})

        self.assertEqual(len(plugin.hooks), 1)

    def test_an_excluded_file_is_not_read(self):
        files = {"agents-atlas.yml": "exclude: [hooks]\n", HOOKS: hooks_file(events("a"))}

        self.assertEqual(self.plugin(files).hooks, [])


class LimitTests(RepoCase):
    def test_hooks_past_the_limit_are_left_out_and_reported(self):
        many = {"Stop": [{"hooks": [{"type": "command", "command": "a"}] * 201}]}

        model = self.read({PLUGIN: manifest(), HOOKS: hooks_file(many)})

        self.assertEqual(len(model.plugins[0].hooks), 200)
        self.assertIn("only the first 200", self.problems(model)[0][1])

    def test_a_file_stops_at_its_limit_of_characters(self):
        many = {"Stop": [{"hooks": [{"type": "prompt", "prompt": "z" * 10_000}] * 60}]}

        model = self.read({PLUGIN: manifest(), HOOKS: hooks_file(many)})

        self.assertEqual(len(model.plugins[0].hooks), 49)
        self.assertIn("left out", self.problems(model)[0][1])

    def test_a_hook_that_does_not_fit_is_left_out_whole(self):
        many = {"Stop": [{"hooks": [{"command": "z" * 10_000, "type": "command"}] * 60}]}

        model = self.read({PLUGIN: manifest(), HOOKS: hooks_file(many)})

        self.assertEqual({hook.type for hook in model.plugins[0].hooks}, {"command"})
        self.assertIn("left out", self.problems(model)[0][1])

    def test_the_maps_of_one_file_share_its_limit(self):
        model = self.read({PLUGIN: manifest(hooks=[events("a")] * 201)})

        self.assertEqual(len(model.plugins[0].hooks), 200)
        self.assertIn("only the first 200", self.problems(model)[0][1])

    def test_arguments_past_the_limit_are_cut_and_reported(self):
        model = self.read({PLUGIN: manifest(), HOOKS: hooks_file(events("a", args=["x"] * 101))})

        self.assertEqual(len(model.plugins[0].hooks[0].args), 100)
        self.assertIn("cut", self.problems(model)[0][1])

    def test_a_long_text_is_cut_and_reported(self):
        model = self.read({PLUGIN: manifest(), HOOKS: hooks_file(events("a" * 10_001))})

        self.assertEqual(model.plugins[0].hooks[0].command, "a" * 10_000 + "…")
        self.assertIn("cut", self.problems(model)[0][1])

    def test_a_deep_or_huge_setting_is_cut_and_reported(self):
        deep: dict = {}
        for _ in range(30):
            deep = {"a": deep}
        for name, value in (("deep", deep), ("wide", list(range(3000)))):
            with self.subTest(name):
                model = self.read({PLUGIN: manifest(), HOOKS: hooks_file(events(**{name: value}))})

                self.assertIn("…", dict(model.plugins[0].hooks[0].settings)[name])
                self.assertIn("cut", self.problems(model)[0][1])


class SecretTests(RepoCase):
    def hook(self, handler: dict):
        value = {"Stop": [{"hooks": [handler]}]}
        return self.plugin({HOOKS: hooks_file(value)}).hooks[0]

    def test_headers_and_variables_keep_only_their_names(self):
        hook = self.hook(
            {
                "type": "http",
                "url": "https://example.test/h",
                "headers": {"Authorization": "Bearer s3cret"},
                "extra": {"env": {"TOKEN": "s3cret"}},
            }
        )

        text = json.dumps(hook.to_dict())

        self.assertNotIn("s3cret", text)
        self.assertIn("Authorization (values not shown)", text)
        self.assertIn("TOKEN", text)

    def test_a_secret_key_is_found_in_any_case_and_with_spaces(self):
        hook = self.hook({"type": "q", "Headers ": {"A": "s3cret"}, "Environment": ["s3cret"]})

        self.assertNotIn("s3cret", json.dumps(hook.to_dict()))

    def test_no_address_keeps_its_credentials(self):
        url = "https://me:s3cret@example.test/h?key=s3cret"
        handlers = (
            {"type": "webhook", "url": url},
            {"type": "HTTP", "url": url},
            {"type": "http", "url": [url]},
            {"type": "http", "url": "https:me:s3cret@example.test/h"},
            {"type": "command", "command": "true", "url": url},
            {"type": "mcp_tool", "server": "a", "tool": "b", "input": {"url": url}},
            {"type": "q", "note": f"see {url}"},
        )
        for handler in handlers:
            with self.subTest(handler=handler):
                self.assertNotIn("s3cret", json.dumps(self.hook(handler).to_dict()))

    def test_a_key_that_is_an_address_keeps_no_credentials(self):
        key = "https://me:s3cret@example.test"
        handler = {"type": "q", key: 1, "input": {key: 2}, "headers": {key: 3}}

        self.assertNotIn("s3cret", json.dumps(self.hook(handler).to_dict()))

    def test_an_address_loses_its_user_password_and_query(self):
        hook = self.hook({"type": "http", "url": "https://me:s3cret@example.test/h?key=s3cret"})

        self.assertEqual(hook.url, "https://example.test/h?…")


class ScriptTests(RepoCase):
    def script(self, command: str, **handler) -> tuple[str | None, str | None]:
        files = {HOOKS: hooks_file(events(command, **handler)), "scripts/run.py": ""}
        hook = self.plugin(files).hooks[0]
        return hook.script, hook.script_path

    def test_the_last_file_below_the_plugin_root_is_the_script(self):
        command = 'bash "${CLAUDE_PLUGIN_ROOT}/a.sh" "${CLAUDE_PLUGIN_ROOT}/scripts/run.py" x'

        self.assertEqual(self.script(command), ("run.py", "scripts/run.py"))

    def test_an_argument_can_name_the_script(self):
        found = self.script("node", args=["${CLAUDE_PLUGIN_ROOT}/scripts/run.py"])

        self.assertEqual(found, ("run.py", "scripts/run.py"))

    def test_a_file_that_is_not_in_the_repository_has_no_path(self):
        self.assertEqual(self.script("python3 ./gone.py"), ("gone.py", None))

    def test_a_later_path_that_is_no_script_is_not_taken(self):
        script = "${CLAUDE_PLUGIN_ROOT}/scripts/run.py"
        for command in (
            f"python3 {script} --config ${{CLAUDE_PLUGIN_ROOT}}/config.json",
            f"python3 {script} | tee ${{CLAUDE_PLUGIN_ROOT}}/logs/a.log",
            f"(python3 {script})",
            f"python3 {script}&&echo hi",
            f"python3 {script}; exit 0",
            f"[ -f {script} ] && python3 {script} || echo none",
        ):
            with self.subTest(command):
                self.assertEqual(self.script(command), ("run.py", "scripts/run.py"))

    def test_an_unsure_command_has_no_script(self):
        root = "${CLAUDE_PLUGIN_ROOT}"
        for command in (
            f"pip install -r {root}/requirements.txt",
            f"test -d {root}/node_modules || npm i --prefix {root}",
            f"cat {root}/scripts/run.py",
            f"bash -c '{root}/scripts/run.py'",
            f"bash {root}/a.sh; bash {root}/b.sh",
            "node -e 'x' scripts/run.py",
            "run.py --all",
            f"bash -lc '{root}/a.py && {root}/b.py'",
            "sh -ec 'rm x; ./y.sh'",
            f"python3 -Ic 'x' {root}/scripts/run.py",
            f"node -r ./pre.js {root}/scripts/run.py",
            "node --require ./pre.js app.js",
            f"cat <<EOF\n{root}/scripts/run.py\nEOF",
            "bash 'unterminated",
        ):
            with self.subTest(command):
                self.assertEqual(self.script(command), (None, None))

    def test_a_hash_inside_a_word_is_not_a_comment(self):
        self.assertEqual(self.script("echo a#b; python3 c#d.py"), ("c#d.py", None))

    def test_errexit_is_not_inline_code(self):
        found = self.script('bash -e "${CLAUDE_PLUGIN_ROOT}/scripts/run.py"')

        self.assertEqual(found, ("run.py", "scripts/run.py"))

    def test_a_path_without_the_plugin_root_is_not_taken_for_a_file_of_the_plugin(self):
        self.assertEqual(self.script("python3 scripts/run.py"), ("run.py", None))

    def test_a_file_with_no_extension_that_the_plugin_has_is_a_script(self):
        files = {HOOKS: hooks_file(events('"${CLAUDE_PLUGIN_ROOT}/bin/tool" x')), "bin/tool": ""}

        self.assertEqual(self.plugin(files).hooks[0].script_path, "bin/tool")

    def test_an_excluded_script_or_one_outside_has_no_path(self):
        files = {
            "agents-atlas.yml": "exclude: [scripts]\n",
            HOOKS: hooks_file(events('bash "${CLAUDE_PLUGIN_ROOT}/scripts/run.py"')),
            "scripts/run.py": "",
        }

        self.assertIsNone(self.plugin(files).hooks[0].script_path)
        self.assertEqual(self.script('bash "${CLAUDE_PLUGIN_ROOT}/../out.sh"'), ("out.sh", None))

    def test_a_command_with_no_file_has_no_script(self):
        self.assertEqual(self.script("echo done > log.sh"), (None, None))


class JsonTests(RepoCase):
    def test_a_plugin_without_hooks_has_no_key(self):
        model = self.read({PLUGIN: manifest(), "skills/brew/SKILL.md": skill()})

        data = model.to_dict()["plugins"][0]

        self.assertNotIn("hooks", data)
        self.assertNotIn("hooks", data["skills"][0])

    def test_a_hook_is_written_with_its_fields(self):
        files = {PLUGIN: manifest(), HOOKS: hooks_file(events("a", timeout=5))}

        data = self.read(files).to_dict()["plugins"][0]["hooks"][0]

        self.assertEqual(
            (data["event"], data["command"], data["timeout"], data["source"]),
            ("Stop", "a", 5, HOOKS),
        )
