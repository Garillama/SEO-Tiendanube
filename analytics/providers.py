import re
import math
import json
from urllib.parse import urlencode,urlsplit
from django.conf import settings
from searchconsole.providers import GoogleClient,SearchError as GoogleError,AUTH_URL,TOKEN_URL

class AnalyticsError(GoogleError):
    def __init__(self,code):
        if code=='incompatible':
            self.code=code
            Exception.__init__(self,'Google no confirmó que las dimensiones y métricas sean compatibles para esta propiedad. No se consultó ese conjunto.')
            return
        super().__init__(code)
        custom={'configuration':'Configura el cliente OAuth y el cifrado de Analytics en el servidor.',
            'scope':'Google no concedió el permiso analytics.readonly.',
            'forbidden':'Google no permite consultar esta propiedad o su flujo web no corresponde al dominio del proyecto.'}
        if code in custom: self.args=(custom[code],)

SearchError=AnalyticsError

SCOPE='https://www.googleapis.com/auth/analytics.readonly'
ADMIN='https://analyticsadmin.googleapis.com/v1beta'
DATA='https://analyticsdata.googleapis.com/v1beta'
METRIC_LABELS={'sessions':'Sesiones','activeUsers':'Usuarios activos','eventCount':'Eventos','ecommercePurchases':'Compras registradas','purchaseRevenue':'Ingresos de compras registrados'}


def configuration():
    uri=settings.GOOGLE_ANALYTICS_REDIRECT_URI
    try:
        parsed=urlsplit(uri)
        valid=parsed.hostname and not(parsed.username or parsed.password or parsed.port or parsed.query or parsed.fragment) and parsed.path=='/integrations/analytics/callback/'
        valid=valid and (parsed.scheme=='https' or (settings.DEBUG and parsed.scheme=='http' and parsed.hostname in {'localhost','127.0.0.1'}))
    except ValueError: valid=False
    # Local development may explicitly use a port; allow only the conventional loopback callback.
    if uri=='http://127.0.0.1:8000/integrations/analytics/callback/' and settings.DEBUG: valid=True
    if not valid or not settings.GOOGLE_ANALYTICS_CLIENT_ID or not settings.GOOGLE_ANALYTICS_CLIENT_SECRET: raise SearchError('configuration')
    return uri


def authorization_url(state):
    return AUTH_URL+'?'+urlencode({'client_id':settings.GOOGLE_ANALYTICS_CLIENT_ID,'redirect_uri':configuration(),'scope':SCOPE,'response_type':'code',
        'state':state,'access_type':'offline','prompt':'consent select_account','include_granted_scopes':'false'})

class AnalyticsClient(GoogleClient):
    def request(self,*args,**kwargs):
        try: return super().request(*args,**kwargs)
        except GoogleError as error: raise AnalyticsError(error.code) from None
    def exchange(self,code):
        return self.request('POST',TOKEN_URL,form={'code':code,'client_id':settings.GOOGLE_ANALYTICS_CLIENT_ID,'client_secret':settings.GOOGLE_ANALYTICS_CLIENT_SECRET,'redirect_uri':configuration(),'grant_type':'authorization_code'})
    def refresh(self,token):
        configuration()
        return self.request('POST',TOKEN_URL,form={'refresh_token':token,'client_id':settings.GOOGLE_ANALYTICS_CLIENT_ID,'client_secret':settings.GOOGLE_ANALYTICS_CLIENT_SECRET,'grant_type':'refresh_token'})
    def properties(self,token):
        response=self.request('GET',ADMIN+'/accountSummaries?pageSize=200',token=token)
        accounts=response.get('accountSummaries',[])
        if not isinstance(accounts,list) or len(accounts)>200: raise SearchError('unavailable')
        result=[]
        for account in accounts:
            if not isinstance(account,dict) or not isinstance(account.get('propertySummaries',[]),list): raise SearchError('unavailable')
            for item in account.get('propertySummaries',[]):
                identifier=item.get('property') if isinstance(item,dict) else None
                if not isinstance(identifier,str) or not re.fullmatch(r'properties/[1-9][0-9]{0,19}',identifier): raise SearchError('unavailable')
                result.append({'id':identifier,'name':str(item.get('displayName',''))[:200]})
                if len(result)>500: raise SearchError('unavailable')
        return {'items':result,'partial':bool(response.get('nextPageToken'))}
    def verify_property(self,token,identifier,domain):
        if not re.fullmatch(r'properties/[1-9][0-9]{0,19}',identifier): raise SearchError('unavailable')
        response=self.request('GET',ADMIN+'/'+identifier+'/dataStreams?pageSize=200',token=token)
        streams=response.get('dataStreams',[])
        if not isinstance(streams,list) or len(streams)>200: raise SearchError('unavailable')
        matched=False
        for stream in streams:
            if not isinstance(stream,dict): raise SearchError('unavailable')
            web=stream.get('webStreamData',{})
            try:
                if isinstance(web,dict) and isinstance(web.get('defaultUri'),str) and urlsplit(web['defaultUri']).hostname==domain: matched=True
            except ValueError: pass
        if not matched: raise SearchError('forbidden')
        return True
    def report(self,token,property_id,domain,start,end,kind):
        definitions={'summary':([],['sessions','activeUsers']), 'landing':(['landingPagePlusQueryString'],['sessions','activeUsers']),
            'events':(['eventName'],['eventCount']), 'commerce':([],['ecommercePurchases','purchaseRevenue'])}
        dimensions,metrics=definitions[kind]
        conditions=[{'filter':{'fieldName':'hostName','stringFilter':{'matchType':'EXACT','value':domain,'caseSensitive':False}}},
            {'filter':{'fieldName':'sessionDefaultChannelGroup','stringFilter':{'matchType':'EXACT','value':'Organic Search'}}}]
        payload={'dateRanges':[{'startDate':start.isoformat(),'endDate':end.isoformat()}], 'dimensions':[{'name':value} for value in dimensions],
            'metrics':[{'name':value} for value in metrics], 'dimensionFilter':{'andGroup':{'expressions':conditions}},'limit':'1000','offset':'0','returnPropertyQuota':True}
        compatibility=self.request('POST',DATA+'/'+property_id+':checkCompatibility',token=token,
            payload={key:payload[key] for key in ('dimensions','metrics','dimensionFilter')})
        for key,metadata_key,expected in [('dimensionCompatibilities','dimensionMetadata',dimensions),('metricCompatibilities','metricMetadata',metrics)]:
            entries=compatibility.get(key,[])
            if not isinstance(entries,list) or any(not isinstance(item,dict) or not isinstance(item.get(metadata_key),dict) for item in entries): raise AnalyticsError('unavailable')
            compatible={item[metadata_key].get('apiName') for item in entries if item.get('compatibility')=='COMPATIBLE'}
            if not set(expected)<=compatible: raise AnalyticsError('incompatible')
        data=self.request('POST',DATA+'/'+property_id+':runReport',token=token,payload=payload)
        rows=data.get('rows',[])
        if not isinstance(rows,list) or len(rows)>1000: raise SearchError('unavailable')
        if [value.get('name') for value in data.get('dimensionHeaders',[])]!=dimensions or [value.get('name') for value in data.get('metricHeaders',[])]!=metrics: raise SearchError('unavailable')
        clean=[]
        for row in rows:
            try:
                keys=[value['value'] for value in row.get('dimensionValues',[])]
                values=[float(value['value']) for value in row['metricValues']]
            except (KeyError,ValueError,TypeError): raise SearchError('unavailable') from None
            if len(keys)!=len(dimensions) or len(values)!=len(metrics) or any(not isinstance(key,str) or len(key)>4096 for key in keys) or any(not math.isfinite(value) or value<0 for value in values): raise SearchError('unavailable')
            clean.append({'keys':keys,'metrics':dict(zip(metrics,values))})
        metadata=data.get('metadata',{})
        if not isinstance(metadata,dict): raise SearchError('unavailable')
        quota=data.get('propertyQuota',{})
        if not isinstance(quota,dict) or len(json.dumps(quota))>32768 or len(json.dumps(metadata))>65536: raise SearchError('unavailable')
        safe_meta={key:metadata[key] for key in ('currencyCode','timeZone','emptyReason','subjectToThresholding','dataLossFromOtherRow','samplingMetadatas','dataTruncationReasons','schemaRestrictionResponse') if key in metadata}
        # Currency and time zone belong to this property; do not silently impose GSC/PT or MXN.
        return {'rows':clean,'metadata':safe_meta,'quota':quota,'row_count':data.get('rowCount'),'limit':1000,'metrics':metrics,'dimensions':dimensions,
            'filters':{'hostName':domain,'sessionDefaultChannelGroup':'Organic Search'}}
