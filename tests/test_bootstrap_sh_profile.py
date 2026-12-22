"""install.sh --cloud hands --profile values to the installer as they were typed, one argument each."""
import test_bootstrap_sh as tbs

# A python3 stub that writes one log line per argument it receives.
PY_ARGS = ('#!/bin/sh\ncase $1 in --version) echo "Python 3.13.1"; exit 0;; esac\n'
           'for a in "$@"; do echo "arg<$a>" >> "$STUB_LOG"; done\n')


class BootstrapProfileTest(tbs.BootstrapTest):
    # reuse the stub harness only: drop the inherited tests so they do not run twice
    locals().update({n: None for n in dir(tbs.BootstrapTest) if n.startswith('test_')})

    def test_profile_values_with_spaces_and_dollars_stay_one_argument(self):
        self.put('python3', PY_ARGS)
        rc, out, log = self.run_sh('--cloud', '--profile', 'address=Two Words', '--profile', 'agent_name=$(touch x)',
                                   '--security', 'automatic', os_name='Linux')
        self.assertEqual(rc, 0, out)
        self.assertEqual(log, ['arg<-m>', 'arg<installer>', 'arg<--cloud>', 'arg<--profile>', 'arg<address=Two Words>',
                               'arg<--profile>', 'arg<agent_name=$(touch x)>', 'arg<--security>', 'arg<automatic>'])
        self.assertFalse((self.tmp / 'x').exists())

    def test_cloud_without_security_passes_no_security_flag(self):
        self.put('python3', PY_ARGS)
        rc, out, log = self.run_sh('--cloud', '--profile', 'address=boss', os_name='Linux')
        self.assertEqual(rc, 0, out)
        self.assertNotIn('arg<--security>', log)
        self.assertIn('arg<address=boss>', log)
