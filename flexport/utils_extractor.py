# -*- coding: utf-8 -*-

# standard library
import os, types, string,datetime
from xlwt import *
import sys, resource
from multiprocessing import Process

import pprint
pp = pprint.PrettyPrinter(indent=2)

try:
  from django.db.models import get_model
except: # django > 1.9
  from django.apps import apps
  def get_model(app,model):
    return apps.get_app_config(app).get_model(model)
  
from django.utils.translation import ugettext as _

# flexport packet
from utils_configure import get_model_elements, get_model_elements_values, get_all_available_elements
from logging_flexport import init_logger
from django.template.loader import render_to_string
from django.http import HttpResponse,Http404
from django.db.models import Q
try:
  from admintools.views.pdf import create_pdf
except:
  # TODO
  def create_pdf():
    pass
from exceptions import IndexError
from decimal import Decimal

################################## UTILS FUNCTIONS ##################################
def adapt_value(value):
  if type(value)!=Decimal:
    return value
  else:
    return float(value)

def rgetattr(instance=None,field=''):
  '''
  Custom robust getattr because Istance can be None
  '''
  if instance==None or field=='':
    return None
  else:
    try:
      out = instance
      for lnk in field.split('.'):
        out = getattr(out,lnk)
      return out
    except:
      return None

def show_mem(message=None):
    mem = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if message:
        print >> sys.stderr, '%s: %s (kb)' % (message, mem)
    return mem
################################## UTIL FUNCTIONS ##################################

import copy
import pandas as pd
from string import ascii_lowercase

#-------------------------- COSTRUZIONE STRUTTURA ------------------------------------

def build_nested_structure(base_model_origin,paths):
  '''
  Serve per realizzare un dizionario di sintesi con tutti i path impostati nell'esportazione
  '''
  OUT = {'fields':[],'children':{}}
  for path in paths:
    base_model = base_model_origin
    current_level = OUT # carico quello iniziale e appendo tutti i percorsi
    __path = path['model'].split('.')
    for j,part in enumerate(__path):
      if part != 'None':
        base_model = base_model._meta.get_field(part).related_model
      if part not in current_level['children']:
        current_level['children'][part] = {'fields':[],'children':{},'model':  base_model}
      if len(__path) == j+1: # se sono in fondo al path
        if path['field'] not in [None,'',u'']:
          fields_name = [path['field']]
        else:
          fields_name = [_field.attname for _field in base_model._meta.fields]
        for field_name in fields_name:
          _obj = base_model()
          if getattr(_obj,field_name+'_keys',None)!=None:
            header = getattr(_obj,field_name+'_keys')
          else:
            header = path['field_header']
          current_level['children'][part]['fields'].append({'name':   field_name,
                                                            'order':  path['order'],
                                                            'header': header,
                                                            'style_column_id': path['style_column_id'],
                                                            'style_field_id':  path['style_field_id'],
                                                            'style_model_id':  path['style_model_id'],
                                                            })
      current_level = current_level['children'][part]
  return OUT

def build_django_paths_fields(base_model_origin,paths):
  OUT = []
  for path in paths:
    base_model = base_model_origin
    __path = path['model'].replace('None.','').replace('None','').split('.')
    if __path != ['']:
      __full_path = '__'.join(__path)
      if path['field'] not in [None,'','None']:
        __full_path = __full_path + '__' + path['field']
      if __full_path!='' and __full_path not in OUT:
        OUT.append(__full_path)
  return OUT

def build_django_paths_models(base_model_origin,paths):
  OUT = []
  for path in paths:
    base_model = base_model_origin
    __path = path['model'].replace('None.','').replace('None','').split('.')
    if __path != ['']:
      __full_path = ''
      __path_internal = []
      for _path in __path:
        print base_model,_path
        if _path!='':
            field = base_model._meta.get_field(_path)
            base_model = field.related_model
            if hasattr(field,'get_related_field'):
              __path_internal.append( field.get_accessor_name() )
            else:
              __path_internal.append( getattr(field,'name') )
      __full_path = '__'.join(__path_internal)
      if __full_path!='' and __full_path not in OUT:
        OUT.append(__full_path)
  return OUT

#-------------------------- ESTRAZIONE DATI TREE ------------------------------------

def _get_instances(instance,part):
  '''
  Funzione di utilità per l'estrazione delle istanze del path
  '''
  if instance==None:
    return []

  #m0 = show_mem()
  field = instance._meta.get_field(part)
  if hasattr(field,'get_accessor_name'):
    part = field.get_accessor_name()
    attr = getattr(instance,part)
  else:
    attr = getattr(instance,part)
  try: # seguo FK INVERSE
    _instances = attr.all()
  except: # seguo FK DIRETTE
    try:
      _instances = [attr]
    except: # esempio per ONETOONE non avvalorate
      _instances = []

  #m1 = show_mem()
  #if m1-m0:
  #  print >> sys.stderr, 'extractor: _get_instances %s.%s.%s - %s %s (kb)' % (type(instance),instance and instance.pk or '',part,m0,m1-m0)

  return _instances

def get_fields(instance,structure):
  FIELDS = []
  for field in structure['fields']:
    if instance == None:
      _value = None
    else:
      _value = rgetattr(instance,field['name'])
    if field['header'] not in ['',None]:
      header = field['header']
    else:
      try:
        header = structure['model']._meta.get_field(field['name']).verbose_name.capitalize()
      except:
        header = field['header']
    FIELDS.append({field['name']:{'value':  _value,
                                  'order':  field['order'],
                                  'header': header,
                                  'style_column_id': field['style_column_id'],
                                  'style_field_id':  field['style_field_id'],
                                  'style_model_id':  field['style_model_id'],
                                  }})
  return FIELDS

def build_nested_data(instance,structure): # structure = {'children':DICT, 'fields': []}
  children = {}
  #m0 = show_mem()
  for key, value in structure['children'].iteritems():
    _instances = _get_instances(instance,key) # sono tutte le istanze data dalla singola chiave del children
    children[key] = []
    for _instance in _instances:
      children[key].append(build_nested_data(_instance,value))
    if len(children[key])==0: # creo la struttura con none come valore dell'elemento
      children[key].append(build_nested_data(None,value))
  #m1 = show_mem()
  #if m1-m0:
  #  print >> sys.stderr, 'extractor: build_nested_data %s.%s - %s %s (kb)' % (type(instance),instance and instance.pk or '',m0,m1-m0)
  return {
    'children': children,
    'fields':   get_fields(instance,structure)
    }

#-------------------------- RICSOTRUZIONE DATI FLAT ---------------------------------- 

def appendi_destra(fields_groups,new_fields): # almeno [[]] , [[]]
  #print fields_groups,new_fields
  if len(new_fields)== 0:
    return fields_groups
  if len(fields_groups)==0:
    return new_fields
  OUT = []
  for fields_group in fields_groups:
    for new_field in new_fields:
      OUT.append(fields_group+new_field)
  return OUT

def add_field(OUT,_field):
  #print '#',_field,'#'
  key,field = [i for i in _field.iteritems()][0]
  val = field['value']

  if (type(field['header']) != types.ListType) and (type(val) not in [types.DictionaryType,types.ListType]):
    #print 'tipo 1',field
    OUT = appendi_destra(OUT,[[field]])


  elif type(val) == types.ListType:
    _OUTPUT = []

    if len(val) > 0 and type(val[0]) != types.DictionaryType:
      #print 'tipo 3 A',field
      for j,_val in enumerate(val):
        header =  field['header'] if (field['header'] not in ['',u'',None]) else key.replace('_',' ').capitalize()
        _OUTPUT.append([{
                  'value':  _val,
                  'order':  field['order'],
                  'header': header,
                  'style_column_id': field['style_column_id'],
                  'style_field_id':  field['style_field_id'],
                  'style_model_id':  field['style_model_id'],
                  }])
      OUT = appendi_destra(OUT,_OUTPUT)
 
    if len(val) > 0 and type(val[0]) == types.DictionaryType: # QUESTA E' L'ULTIMA COSA DA SISTEMARE....
      #print '---------------------------'
      #print 'tipo 3 B',field
      for j,_val in enumerate(val):
       # ***
        __OUTPUT = []
        if field['header']==None:
          keys = [key in val.keys()]
        else:
          keys = field['header']
        for key in keys:
          #values_by_keys = []
          #try:
          # _value = _val[key]
          #except:
          #  _value = None
          __OUTPUT.append(
                     {
                       'value':  _val.get(key,None),
                       'order':  field['order'],
                       'header': key.replace('_',' ').capitalize(),
                       'style_column_id': field['style_column_id'],
                       'style_field_id':  field['style_field_id'],
                       'style_model_id':  field['style_model_id'],
                       })
        _OUTPUT.append(__OUTPUT)
      #print
      #print _OUTPUT
      #print
      #print '---------------------------'
      OUT = appendi_destra(OUT,_OUTPUT)
      
      
      
  elif (type(val) == types.DictionaryType) or (type(field['header']) == types.ListType): # *** prima era or
    #print 'tipo 2',field
    
    if field['header'] in ['',u'',None]:
      keys = list(val.keys())
    else:
      keys = field['header']
    #raise Exception('test')
    for key in keys:
      #raise Exception(key,val,val.get(key,None))
      OUT = appendi_destra(OUT,[[{
              'value':  val.get(key,None) if val!=None else None,
              'order':  field['order'],
              'header': key.replace('_',' ').capitalize(),
              'style_column_id': field['style_column_id'],
              'style_field_id':  field['style_field_id'],
              'style_model_id':  field['style_model_id'],
              }]])


  return OUT

def get_flat_fields(data,OUT = []):# NOTA: ritorna [[A,B,C]] oppure [[A,B,C1],[A,B,C2]] nel caso in cui uno o piu campi ritona piu valori
  # NOTA: questo attraversa in modo opportuno tutta la struttura creata contente i dati... ora deve farli flat
  # NOTA : attenzione -> qui devo anche duplicare le righe e appendere dentro dati (solo su quel percorso)
  for field in data['fields']:
    OUT = add_field(OUT,field) # questo lavora con campi dict, list, list(dict), ecc.
  for key, child in data['children'].iteritems(): # ogni children ha una chiave -> se ho [] faccio spazio, altrimenti duplico le righe se > 1
    _OUT = []
    for _c in child:
      _OUT += get_flat_fields(_c)
    OUT = appendi_destra(OUT,_OUT)
  return OUT

################################## MAIN FUNCTION ##################################

def _extractor(export,filepath=None,qs=None,show=False):
  '''
  Funzione per esportazione configurabile di attributi di istenze dei modelli
  '''
  base_model = get_model(export.app, export.model.model)
  if not qs:
    qs = base_model.objects.all()[:300]
  if filepath==None:
    filepath = export.get_filepath()

  ############################# EXCEL HEADER #############################
  if export.file_type in ['xlsx','xls']:
    if export.file_type == 'xls':
      writer    = pd.ExcelWriter(filepath, engine='xlwt',options={'encoding':'utf-8'})
    else: # default xlsx
      writer    = pd.ExcelWriter(filepath, engine='xlsxwriter')
    workbook  = writer.book
    STILI = {}
    from .models import StyleExport # se lo metto in cima al file da problemi perchè urls risolve prima questo url a causa di action dinamiche prima dei models
    # AGGIUNGO STILI SCELTI
    for style in StyleExport.objects.filter(Q(id__in=[#rgetattr(export.style_field,'id'),
                                                      rgetattr(export.style_model,'id'),
                                                      rgetattr(export.style_column,'id')])|
                                         #   Q(id__in=export.fieldexport_set.values_list('style_field__id'))|
                                            Q(id__in=export.fieldexport_set.values_list('style_model__id'))|
                                            Q(id__in=export.fieldexport_set.values_list('style_column__id'))
                                            ).distinct().order_by('id'):
      STILI[style.id] = workbook.add_format(style.css)
  ##########################################################
  # ELABORO OGNI SHEET
  dfs = []
  for sheet in export.sheetexport_set.all():
    if show: print 1
    # CREAZIONE STRUTTURA DICT DELLA CONFIGURAZIONE
    paths     = sheet.fieldexport_set.values('model','field','order','field_header','style_column_id','style_field_id','style_model_id').distinct()
    structure = build_nested_structure(base_model,paths)['children']['None']
    #print build_django_paths(base_model,paths)
    #pp.pprint(structure)
    ROWS_OUT  = []
    # ELABORO IL QUERYSET
    if len(list(qs)) > 0:
      if show: print 2
      #show_mem('extractor - before qs iteration')
      #mem = 0
      models_paths = build_django_paths_models(base_model,paths)
      if show: print models_paths
      for j,instance in enumerate(qs.prefetch_related(*models_paths).only()):
        if show: print 3
        # CREAZIONE DATI
        #m0 = show_mem()
        data      = build_nested_data(instance,structure)
        #m1 = show_mem()
        data_flat = get_flat_fields(data)
        #m2 = show_mem()
        #print >> sys.stderr, 'extractor: instance %s - %s %s %s (kb)' % (instance.pk,m0,m1-m0,m2-m1)
        #mem += m2-m0
        for a in data_flat:
          ROWS_OUT.append([adapt_value(i['value']) for i in a])
        # CREAZIONE HEADER
        if j==0:
          num_colonne = len(data_flat)
          num_righe   = len(data_flat[0])
          _header_columns = [i['header'] for i in data_flat[0]]
          _header_order   = [i['header'] for i in sorted(data_flat[0], key=lambda k: k['order']) ]
      #print >>sys.stderr, "allocated from qs: %s (kb)" % mem
      #show_mem('extractor - after qs iteration')
      # CARICO I DATI NELLO SHEET
      df = pd.DataFrame(ROWS_OUT)
      df.columns = _header_columns
      # RIORDINO LE COLONNE
      df = df[_header_order]
      #show_mem('extractor - after data frame')
      ############################# EXCEL EXPORT #############################
      if export.file_type in ['xlsx','xls']:
        # ESPORTO I DATI
        df.to_excel(writer,sheet_name=sheet.sheet_name,index=False)
        # APPLICO GLI STILI DELLO SHEET
        worksheet = writer.sheets[sheet.sheet_name]
        for j,col in enumerate(data_flat[0]):
          #print j
          column_style_id = col['style_column_id'] or rgetattr(export.style_model,'id')
          if column_style_id > 0:
            worksheet.conditional_format(1,j,num_colonne+1,j, {'type': 'no_errors','format': STILI[column_style_id]})
          model_style_id = col['style_model_id'] or rgetattr(export.style_model,'id')
          if model_style_id > 0:
            worksheet.conditional_format(0,j,0,j, {'type': 'no_errors','format': STILI[model_style_id]})
    #  else:
      dfs.append(df)
  ##########################################################
  if filepath: # BUG: scrive nel filesystem con lo stesso nome => problema concorrenza
    if os.path.exists(filepath):
      try:
        os.unlink(filepath)
      except:
        raise Exception(_('Cannot delete old temporary file: %(filepath)s') % ({'filepath':filepath}))
  ############################# SAVE FILE #############################
  if len(dfs)== 0:
    raise Http404
    
  if export.file_type in ['xlsx','xls']:
    writer.save()
  elif export.file_type == 'html': # occhio che qui ci deve essere solo uno sheet
    f = open(filepath, "w")
    # NOTA: qui uso l'ultimo df
    html = render_to_string(os.path.basename(export.template.template.name), {
             'COLUMNS_HEADER': df.columns, # NOTA: lavorare sul porting dell'html
             'ROWS_RESTORED':  df,
             })
    f.write(html)
    f.close()
  elif export.file_type == 'pdf': # occhio che qui ci deve essere solo uno sheet
    html = render_to_string(os.path.basename(export.template.template.name), {
             'COLUMNS_HEADER': df.columns, # NOTA: lavorare sul porting dell'html
             'ROWS_RESTORED':  df,
             })
    payload_out = {
      'attachment': True, 
      'filename':   filepath,
      'html':       html
      }
    create_pdf(payload_out,save=True)
  else:
    raise Exception(_('No filetype found for saving'))

def extractor(export,filepath=None,qs=None):
  p = Process(target=_extractor,args=(export,filepath,qs))
  p.start()
  p.join()
  try:
    from users.utils import MpaReconnect
    MpaReconnect()
  except:
    pass
  