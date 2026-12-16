"""W2: host-owned verification semantics (no model, Docker or candidate execution)."""
import ast
import copy
import unittest

import sofie_verifier as v


def view():
    return {"status":"APPROVED","sha256":"a"*64,"scope":["app.py"],
            "document":{"tasks":[{"id":"T1","requirements":["R1"]},
                                 {"id":"T2","requirements":["R2"]}]}}


def example(cid="C1",tid="T1",rid="R1",expected=4):
    return {"id":cid,"task_id":tid,"requirement_id":rid,"module":"app","function":"operation",
            "kind":"example","args":[2,2],"kwargs":{},"expected":expected}


def property_check(predicate="commutative"):
    return {"id":"C2","task_id":"T2","requirement_id":"R2","module":"app","function":"operation",
            "kind":"property","predicate":predicate,"generator":{"version":"int-v1","seed":42,
                      "cases":6,"low":3,"high":10}}


def manifest(second=None):
    return {"schema_version":1,"adapter":v.ADAPTER,"spec_sha256":"a"*64,
            "checks":[example(),second or example("C2","T2","R2")]}


def transport(calls,fn):
    return {"status":"OK","container_removed":True,
            "rows":[{"id":c["id"],"kind":"values","values":fn(c)} for c in calls]}


class VerifierTests(unittest.TestCase):
    files={"app.py":"def operation(a,b):\n    return a+b\n"}

    def test_manifest_requires_full_traceability_and_current_revision(self):
        v.validate_manifest(manifest(),view())
        for mutate in (lambda m:m["checks"].pop(),
                       lambda m:m.update(spec_sha256="b"*64),
                       lambda m:m["checks"][1].update(id="C1"),
                       lambda m:m["checks"][0].update(requirement_id="R2"),
                       lambda m:m["checks"][0].update(module="os"),
                       lambda m:m["checks"][0].update(command="echo PASS"),
                       lambda m:m["checks"][0].update(expected=float("nan"))):
            m=manifest()
            mutate(m)
            with self.assertRaises(v.VerificationError):
                v.validate_manifest(m,view())

    def test_host_oracle_and_no_expected_values_in_worker_payload(self):
        seen=[]
        def runner(files,calls):
            seen.extend(calls)
            for call in calls:
                self.assertEqual(set(call),{"id","module","path","function","args","kwargs","predicate"})
            return transport(calls,lambda c:[sum(c["args"])])
        result=v.verify(self.files,manifest(),view(),["T1","T2"],runner=runner)
        self.assertEqual(result["status"],"PASS")
        self.assertEqual(result["case_count"],2)
        self.assertEqual(len(seen),2)
        self.assertTrue(all(c["status"]=="PASS" for c in result["checks"]))
        self.assertTrue(result["container_removed"])

    def test_typed_equality_does_not_coerce_boolean_or_float(self):
        m=manifest()
        m["checks"][0]["expected"]=1
        for value in (True,1.0,"1",None):
            result=v.verify(self.files,m,view(),["T1"],
                            runner=lambda f,c:transport(c,lambda _: [value]))
            self.assertEqual(result["status"],"FAIL")
        result=v.verify(self.files,m,view(),["T1"],
                        runner=lambda f,c:transport(c,lambda _: [1]))
        self.assertEqual(result["status"],"PASS")

    def test_worker_claim_cannot_pass_and_missing_or_duplicate_rows_are_unknown(self):
        def runner(files,calls):
            return {"status":"OK","container_removed":True,
                    "rows":[{"id":calls[0]["id"],"kind":"PASS"}]}
        self.assertEqual(v.verify(self.files,manifest(),view(),["T1"],runner=runner)["status"],"UNKNOWN")
        for rows in ([],[{"id":"C1:0","kind":"values","values":[4]}]*2,
                     [{"id":"wrong","kind":"values","values":[4]}],
                     [{"id":"C1:0","kind":"values","values":[4,4]}]):
            result=v.verify(self.files,manifest(),view(),["T1"],
                            runner=lambda f,c:{"status":"OK","container_removed":True,"rows":rows})
            self.assertEqual(result["status"],"UNKNOWN")

    def test_exception_fail_and_infrastructure_unknown(self):
        for kind,status in (("exception","FAIL"),("unknown","UNKNOWN")):
            result=v.verify(self.files,manifest(),view(),["T1"],
                            runner=lambda f,c:{"status":"OK","container_removed":True,
                               "rows":[{"id":c[0]["id"],"kind":kind}]})
            self.assertEqual(result["status"],status)
        result=v.verify(self.files,manifest(),view(),["T1"],
                        runner=lambda f,c:{"status":"OK","container_removed":False,
                                           "rows":[{"id":c[0]["id"],"kind":"values","values":[4]}]})
        self.assertEqual(result["status"],"UNKNOWN")
        self.assertFalse(result["container_removed"])

    def test_property_seed_replay_and_relations(self):
        for predicate in ("commutative","idempotent"):
            m=manifest(property_check(predicate))
            pairs=v.cases(m,view(),["T2"])
            self.assertEqual(pairs,v.cases(copy.deepcopy(m),view(),["T2"]))
            self.assertEqual(len(pairs),6)
            def values(call):
                n=sum(call["args"]) if predicate=="commutative" else abs(call["args"][0])
                return [n,n]
            result=v.verify(self.files,m,view(),["T2"],runner=lambda f,c:transport(c,values))
            self.assertEqual(result["status"],"PASS")
            self.assertEqual(result["checks"][0]["generator"]["seed"],42)

    def test_observed_property_counterexample_and_bounded_shrink(self):
        m=manifest(property_check())
        def runner(files,calls):
            return transport(calls,lambda c:[c["args"][0]-c["args"][1],c["args"][1]-c["args"][0]])
        result=v.verify(self.files,m,view(),["T2"],runner=runner)
        self.assertEqual(result["status"],"FAIL")
        counter=result["checks"][0]["counterexample"]
        self.assertLessEqual(counter["attempted"],v.SHRINK_LIMIT)
        self.assertNotEqual(counter["minimized"][0],counter["minimized"][1])
        self.assertEqual(counter["generator"]["seed"],42)

    def test_optional_shrink_cannot_hide_cleanup_failure(self):
        m=manifest(property_check())
        def runner(files,calls):
            if ":shrink:" in calls[0]["id"]:
                return {"status":"UNKNOWN","container_removed":False}
            return transport(calls,lambda c:[c["args"][0]-c["args"][1],c["args"][1]-c["args"][0]])
        result=v.verify(self.files,m,view(),["T2"],runner=runner)
        self.assertEqual(result["status"],"UNKNOWN")
        self.assertFalse(result["container_removed"])
        self.assertEqual(result["reason"],"SHRINK_CLEANUP_UNCONFIRMED")

    def test_protocol_limits_and_strict_json(self):
        for raw in (b'{"x":1,"x":2}',b'{"x":NaN}',b'{"x":Infinity}'):
            with self.assertRaises(v.VerificationError):
                v.strict_json(raw)
        for value in ({"x":2**64},[float("inf")],[[[[[[[[[[0]]]]]]]]]],"x"*8193):
            with self.assertRaises(v.VerificationError):
                v.bounded_value(value)
        m=manifest(property_check())
        m["checks"][1]["generator"]["cases"]=64
        with self.assertRaises(v.VerificationError):
            v.validate_manifest(m,view())

    def test_isolation_contract_rejects_unsafe_docker_configuration(self):
        user="1000:1000"
        info={"Image":v.runtime.IMAGE,"Config":{"User":user},"Mounts":[],
              "HostConfig":{"NetworkMode":"none","Privileged":False,"ReadonlyRootfs":True,
                "CapDrop":["ALL"],"PidMode":"","IpcMode":"private","Memory":512*1024**2,
                "MemorySwap":512*1024**2,"NanoCpus":1000000000,"PidsLimit":64,
                "Tmpfs":{"/tmp":"rw,nosuid,nodev,noexec,size=32m,mode=1777"},
                "SecurityOpt":["no-new-privileges"]}}
        self.assertTrue(v.isolated(info,user))
        for field,value in (("NetworkMode","bridge"),("Privileged",True),("CapAdd",["SYS_ADMIN"]),
                            ("Binds",["/host:/host"]),("ReadonlyRootfs",False),
                            ("SecurityOpt",["no-new-privileges","seccomp=unconfined"]),
                            ("Tmpfs",{"/tmp":"rw,size=32m"})):
            changed=copy.deepcopy(info)
            changed["HostConfig"][field]=value
            self.assertFalse(v.isolated(changed,user))

    def test_fixed_worker_and_child_compile_without_executing(self):
        source=v.WORKER.read_text()
        compile(source,str(v.WORKER),"exec")
        tree=ast.parse(source)
        child=next(ast.literal_eval(n.value) for n in tree.body
                   if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="CHILD" for t in n.targets))
        compile(child,"<fixed child>","exec")


if __name__=="__main__":
    unittest.main()
