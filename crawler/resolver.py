"""Validate the exact addresses delivered to Twisted's connector, not a preflight DNS lookup."""
from scrapy.resolver import CachingHostnameResolver
from twisted.internet.interfaces import IResolutionReceiver
from zope.interface import implementer

from .policy import public_address

BLOCKED_HOSTS = set()


@implementer(IResolutionReceiver)
class PublicReceiver:
    def __init__(self, receiver, hostname):
        self.receiver, self.hostname = receiver, hostname
        self.addresses = []

    def resolutionBegan(self, resolution):
        self.receiver.resolutionBegan(resolution)

    def addressResolved(self, address):
        self.addresses.append(address)

    def resolutionComplete(self):
        if self.addresses and all(public_address(getattr(address, "host", "")) for address in self.addresses):
            for address in self.addresses:
                self.receiver.addressResolved(address)
        elif self.addresses:
            BLOCKED_HOSTS.add(self.hostname)
        self.receiver.resolutionComplete()


class PublicResolver(CachingHostnameResolver):
    def resolveHostName(self, resolutionReceiver, hostName, portNumber=0, addressTypes=None, transportSemantics="TCP"):
        return super().resolveHostName(PublicReceiver(resolutionReceiver, hostName), hostName, portNumber, addressTypes, transportSemantics)
