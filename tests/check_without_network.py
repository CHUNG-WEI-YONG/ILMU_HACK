"""Run the HTTP workflow suite with in-process HTTP streams on machines that block loopback clients."""
import http.client
import io
import sys
import unittest
from unittest.mock import patch
import test_workflow as suite
import app

class Wire:
    def __init__(self,conn):
        self.conn=conn
        self.request=io.BytesIO()
        self.response=io.BytesIO()
    def sendall(self,data):
        self.request.write(data)
    def makefile(self,mode,*args):
        if mode=="rb":
            server=suite.Workflow.server
            from types import SimpleNamespace
            sandbox=self.conn.port!=server.server_port
            target=SimpleNamespace(is_sandbox=True) if sandbox else server
            incoming=io.BytesIO(self.request.getvalue())
            outgoing=self.response
            class InternalRequest:
                def makefile(self,mode,*args):
                    return incoming
                def sendall(self,data):
                    outgoing.write(data)
            app.Handler(InternalRequest(),("127.0.0.1",12345),target)
            return io.BytesIO(outgoing.getvalue())
        raise RuntimeError("Unexpected stream")
    def close(self):
        pass

def connect(conn):
    conn.sock=Wire(conn)

if __name__=="__main__":
    with patch.object(http.client.HTTPConnection,"connect",connect), patch.dict("os.environ",{"NO_PROXY":"*"}):
        outcome=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(suite))
    sys.exit(not outcome.wasSuccessful())

